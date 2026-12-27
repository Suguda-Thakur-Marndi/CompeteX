"""Unified concurrent competitor intelligence workflow orchestrating all 5 core APIs."""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from datetime import UTC, datetime
from io import BytesIO
from typing import Any
from urllib.parse import urlparse
from uuid import UUID
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.exceptions import AuthorizationError, ConflictError, NotFoundError
from app.core.logging import redact_sensitive_text
from app.models.external_intelligence import (
    ExternalResearchJob,
    ExternalResearchJobStatus,
    ExternalResearchSource,
)
from app.models.membership import OrganizationMembership, OrganizationRole
from app.models.organization import Organization
from app.models.user import User
from app.providers.base import (
    NormalizedSourceRecord,
    ProviderError,
    ProviderName,
    ProviderStatus,
    deduplicate_sources,
    extract_domain,
)
from app.providers.registry import ExternalProviderRegistry
from app.services.sessions import record_audit_event
from app.strategic_intelligence.pdf_renderer import _NumberedCanvas

logger = logging.getLogger(__name__)

_ACTIVE_CANCEL_EVENTS: dict[UUID, asyncio.Event] = {}


def _extract_candidate_urls(
    explicit_urls: list[str],
    discovered: list[NormalizedSourceRecord],
    max_urls: int = 3,
) -> list[str]:
    """Return validated unique URLs prioritizing user-supplied competitor sites."""
    ordered: list[str] = []
    seen_domains: set[str] = set()
    for raw in explicit_urls:
        u = (raw or "").strip()
        if u.startswith(("http://", "https://")):
            dom = extract_domain(u) or u
            if dom not in seen_domains:
                ordered.append(u)
                seen_domains.add(dom)
    for rec in discovered:
        if len(ordered) >= max_urls:
            break
        u = (rec.url or "").strip()
        if not u.startswith(("http://", "https://")):
            continue
        dom = extract_domain(u) or u
        # Prefer homepage/root product pages when auto-selecting discovered domains.
        parsed = urlparse(u)
        if dom not in seen_domains and len(parsed.path.strip("/").split("/")) <= 2:
            ordered.append(u)
            seen_domains.add(dom)
    return ordered[:max_urls]


def _build_markdown_export(job: ExternalResearchJob, sources: list[ExternalResearchSource]) -> str:
    """Render grounded Markdown brief preserving citations, dates, and missing provider gaps."""
    analysis = job.analysis_json or {}
    lines: list[str] = [
        f"# Competitor Intelligence Report: {job.company_name}",
        "",
        f"- **Industry:** {job.industry}",
        f"- **Objective:** {job.objective}",
        f"- **Status:** {job.status}",
        (
            f"- **Generated / Completed:** "
            f"{job.completed_at.isoformat() if job.completed_at else 'n/a'}"
        ),
        f"- **Missing / Unavailable Providers:** {', '.join(job.missing_providers_json) or 'None'}",
        "",
        "## Executive Summary",
        str(analysis.get("executive_summary") or "No synthesis available."),
        "",
    ]
    if job.warnings_json:
        lines.append("## Data Quality & Provider Warnings")
        lines.extend([f"- {w}" for w in job.warnings_json])
        lines.append("")

    profiles = analysis.get("competitor_profiles") or []
    if profiles:
        lines.append("## Competitor Overview")
        for prof in profiles:
            lines.append(f"### {prof.get('name', 'Competitor')}")
            lines.append(str(prof.get("summary") or ""))
            if prof.get("pricing_notes"):
                lines.append(f"- **Pricing notes:** {prof['pricing_notes']}")
            if prof.get("source_urls"):
                lines.append(f"- **Sources:** {', '.join(prof['source_urls'])}")
            lines.append("")

    features = analysis.get("feature_comparison_notes") or []
    if features:
        lines.append("## Product & Feature Comparison")
        for st in features:
            urls = ", ".join(st.get("source_urls") or [])
            cls = st.get("classification", "ai_interpretation")
            lines.append(f"- [{cls}] {st.get('claim', '')}" + (f" ({urls})" if urls else ""))
        lines.append("")

    swot = analysis.get("swot") or {}
    if any(swot.get(k) for k in ("strengths", "weaknesses", "opportunities", "threats")):
        lines.append("## SWOT Analysis")
        for section in ("strengths", "weaknesses", "opportunities", "threats"):
            items = swot.get(section) or []
            if items:
                lines.append(f"### {section.title()}")
                for st in items:
                    urls = ", ".join(st.get("source_urls") or [])
                    cls = st.get("classification", "ai_interpretation")
                    lines.append(
                        f"- [{cls}] {st.get('claim', '')}" + (f" ({urls})" if urls else "")
                    )
                lines.append("")

    positioning = analysis.get("market_positioning") or []
    if positioning:
        lines.append("## Market Positioning")
        for st in positioning:
            urls = ", ".join(st.get("source_urls") or [])
            cls = st.get("classification", "ai_interpretation")
            lines.append(f"- [{cls}] {st.get('claim', '')}" + (f" ({urls})" if urls else ""))
        lines.append("")

    recs = analysis.get("strategic_recommendations") or []
    if recs:
        lines.append("## Strategic Recommendations")
        for st in recs:
            urls = ", ".join(st.get("source_urls") or [])
            cls = st.get("classification", "ai_interpretation")
            lines.append(f"- [{cls}] {st.get('claim', '')}" + (f" ({urls})" if urls else ""))
        lines.append("")

    news_summaries = analysis.get("news_summaries") or []
    if news_summaries:
        lines.append("## News & Announcements")
        for n in news_summaries:
            lines.append(
                f"- **{n.get('title', 'Article')}** ({n.get('source_publisher') or 'Unknown'}; "
                f"published={n.get('published_at') or 'unknown'}; "
                f"collected={n.get('collected_at')})"
                f" — {n.get('short_summary', '')} [{n.get('url', '')}]"
            )
        lines.append("")

    lines.append(f"## Attributed Sources ({len(sources)})")
    for idx, src in enumerate(sources, start=1):
        pub = src.published_at.isoformat() if src.published_at else "unknown"
        rank = f", rank={src.rank_position}" if src.rank_position is not None else ""
        lines.append(
            f"{idx}. [{src.provider_name}] **{src.title}** — {src.url} "
            f"(published={pub}, collected={src.collected_at.isoformat()}{rank})"
        )
    return "\n".join(lines)


def _build_pdf_export(job: ExternalResearchJob, sources: list[ExternalResearchSource]) -> bytes:
    """Render PDF brief using existing ReportLab `_NumberedCanvas` chrome."""
    buffer = BytesIO()
    title = f"Competitor Brief — {job.company_name}"
    doc = SimpleDocTemplate(
        buffer,
        pagesize=LETTER,
        leftMargin=0.65 * inch,
        rightMargin=0.65 * inch,
        topMargin=0.78 * inch,
        bottomMargin=0.75 * inch,
        title=title,
    )
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("H1", parent=styles["Heading1"], textColor=colors.HexColor("#0F172A"))
    h2 = ParagraphStyle("H2", parent=styles["Heading2"], textColor=colors.HexColor("#1D4ED8"))
    body = ParagraphStyle("Body", parent=styles["BodyText"], fontSize=9.5, leading=13.5)

    md_text = _build_markdown_export(job, sources)
    story: list[Any] = []
    for line in md_text.splitlines():
        raw = line.strip()
        if not raw:
            story.append(Spacer(1, 5))
            continue
        if raw.startswith("# "):
            story.append(Paragraph(escape(raw[2:]), h1))
        elif raw.startswith("## ") or raw.startswith("### "):
            story.append(Paragraph(escape(raw.lstrip("# ").strip()), h2))
        else:
            story.append(Paragraph(escape(raw), body))

    doc.build(
        story,
        canvasmaker=lambda *args, **kwargs: _NumberedCanvas(*args, report_title=title, **kwargs),
    )
    return buffer.getvalue()


class CompetitorIntelligenceWorkflow:
    """Orchestrates unified 5-API competitor research jobs with tenant isolation & resilience."""

    def __init__(
        self,
        *,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
        registry: ExternalProviderRegistry,
    ) -> None:
        self.settings = settings
        self.session_factory = session_factory
        self.registry = registry

    async def require_membership(
        self,
        session: AsyncSession,
        user: User,
        organization_id: UUID,
        *,
        require_writer: bool = False,
    ) -> OrganizationMembership:
        org = (
            await session.execute(select(Organization).where(Organization.id == organization_id))
        ).scalar_one_or_none()
        if org is None:
            raise NotFoundError("Organization not found")
        mem = (
            await session.execute(
                select(OrganizationMembership).where(
                    OrganizationMembership.organization_id == organization_id,
                    OrganizationMembership.user_id == user.id,
                )
            )
        ).scalar_one_or_none()
        if mem is None:
            raise AuthorizationError("Not a member of this organization")
        if require_writer and mem.role == OrganizationRole.VIEWER.value:
            raise AuthorizationError("Viewer role cannot launch or mutate intelligence jobs")
        return mem

    async def create_job(
        self,
        session: AsyncSession,
        user: User,
        *,
        organization_id: UUID,
        company_name: str,
        industry: str,
        objective: str,
        competitor_names: list[str],
        competitor_urls: list[str],
        idempotency_key: str | None = None,
        options: dict[str, Any] | None = None,
    ) -> tuple[ExternalResearchJob, bool]:
        """Create an org-scoped research job honoring idempotency keys. Returns (job, created)."""
        await self.require_membership(session, user, organization_id, require_writer=True)

        clean_key = (idempotency_key or "").strip() or None
        if clean_key:
            existing = (
                await session.execute(
                    select(ExternalResearchJob).where(
                        ExternalResearchJob.organization_id == organization_id,
                        ExternalResearchJob.idempotency_key == clean_key,
                    )
                )
            ).scalar_one_or_none()
            if existing is not None:
                return existing, False

        job = ExternalResearchJob(
            organization_id=organization_id,
            created_by_id=user.id,
            idempotency_key=clean_key,
            company_name=company_name.strip(),
            industry=industry.strip(),
            objective=objective.strip(),
            competitor_names_json=[c.strip() for c in competitor_names if c and c.strip()][:10],
            competitor_urls_json=[u.strip() for u in competitor_urls if u and u.strip()][:10],
            options_json=dict(options or {}),
            status=ExternalResearchJobStatus.QUEUED.value,
            current_stage="queued",
            progress_pct=0,
        )
        session.add(job)
        await session.flush()
        await record_audit_event(
            session,
            organization_id=organization_id,
            actor_user_id=user.id,
            event_type="external_intelligence_job_created",
            target_type="external_research_job",
            target_id=str(job.id),
            outcome="success",
            details={"company_name": job.company_name, "industry": job.industry},
        )
        await session.commit()
        await session.refresh(job)
        return job, True

    async def cancel_job(
        self,
        session: AsyncSession,
        user: User,
        job_id: UUID,
    ) -> ExternalResearchJob:
        job = await session.get(ExternalResearchJob, job_id)
        if job is None:
            raise NotFoundError("Research job not found")
        await self.require_membership(session, user, job.organization_id, require_writer=True)

        if job.status in (
            ExternalResearchJobStatus.COMPLETED.value,
            ExternalResearchJobStatus.PARTIAL_SUCCESS.value,
            ExternalResearchJobStatus.FAILED.value,
            ExternalResearchJobStatus.CANCELLED.value,
        ):
            raise ConflictError(f"Job in terminal status '{job.status}' cannot be cancelled")

        ev = _ACTIVE_CANCEL_EVENTS.get(job.id)
        if ev is not None:
            ev.set()
        job.status = ExternalResearchJobStatus.CANCELLED.value
        job.current_stage = "cancelled"
        job.cancelled_at = datetime.now(UTC)
        job.completed_at = datetime.now(UTC)
        await record_audit_event(
            session,
            organization_id=job.organization_id,
            actor_user_id=user.id,
            event_type="external_intelligence_job_cancelled",
            target_type="external_research_job",
            target_id=str(job.id),
            outcome="success",
        )
        await session.commit()
        await session.refresh(job)
        return job

    async def prepare_retry(
        self,
        session: AsyncSession,
        user: User,
        job_id: UUID,
    ) -> ExternalResearchJob:
        job = await session.get(ExternalResearchJob, job_id)
        if job is None:
            raise NotFoundError("Research job not found")
        await self.require_membership(session, user, job.organization_id, require_writer=True)
        if job.status not in (
            ExternalResearchJobStatus.FAILED.value,
            ExternalResearchJobStatus.PARTIAL_SUCCESS.value,
            ExternalResearchJobStatus.CANCELLED.value,
        ):
            raise ConflictError(f"Job in status '{job.status}' cannot be retried")
        if job.attempt_count >= 5:
            raise ConflictError("Maximum retry limit (5 attempts) reached for this job")

        job.status = ExternalResearchJobStatus.QUEUED.value
        job.current_stage = "queued_retry"
        job.progress_pct = 0
        job.error_summary = None
        job.cancelled_at = None
        job.completed_at = None
        await session.commit()
        await session.refresh(job)
        return job

    async def run_job(self, job_id: UUID) -> None:
        """Execute full concurrent 5-API research pipeline for the persisted job."""
        cancel_event = _ACTIVE_CANCEL_EVENTS.setdefault(job_id, asyncio.Event())
        deadline_s = max(15.0, float(self.settings.intelligence_job_deadline_seconds))
        per_provider_timeout = max(5.0, float(self.settings.intelligence_provider_timeout_seconds))

        try:
            await asyncio.wait_for(
                self._execute_pipeline(
                    job_id,
                    cancel_event=cancel_event,
                    per_provider_timeout=per_provider_timeout,
                ),
                timeout=deadline_s,
            )
        except TimeoutError:
            async with self.session_factory() as session:
                job = await session.get(ExternalResearchJob, job_id)
                if job is not None and job.status == ExternalResearchJobStatus.RUNNING.value:
                    job.status = ExternalResearchJobStatus.FAILED.value
                    job.current_stage = "deadline_exceeded"
                    job.error_summary = f"Job exceeded overall deadline of {deadline_s:.0f}s."
                    job.completed_at = datetime.now(UTC)
                    await session.commit()
        finally:
            _ACTIVE_CANCEL_EVENTS.pop(job_id, None)

    async def _call_guarded(
        self,
        coro: Any,
        *,
        provider: ProviderName,
        timeout_s: float,
        provider_statuses: dict[str, Any],
        missing_providers: list[str],
        warnings: list[str],
    ) -> list[NormalizedSourceRecord]:
        try:
            records = await asyncio.wait_for(coro, timeout=timeout_s)
            provider_statuses[provider.value] = {
                "status": ProviderStatus.AVAILABLE.value,
                "records_collected": len(records),
                "message": f"Collected {len(records)} record(s).",
            }
            return records
        except TimeoutError:
            provider_statuses[provider.value] = {
                "status": ProviderStatus.UNAVAILABLE.value,
                "records_collected": 0,
                "message": f"{provider.value} timed out after {timeout_s:.0f}s.",
            }
            missing_providers.append(provider.value)
            warnings.append(f"{provider.value} timed out; partial results retained.")
            return []
        except ProviderError as exc:
            provider_statuses[provider.value] = {
                "status": exc.provider_status.value,
                "records_collected": 0,
                "error_code": exc.code,
                "message": redact_sensitive_text(exc.message),
            }
            missing_providers.append(provider.value)
            warnings.append(f"{provider.value}: {redact_sensitive_text(exc.message)}")
            return []
        except Exception as exc:
            safe_msg = f"{provider.value} unexpected error ({type(exc).__name__})"
            provider_statuses[provider.value] = {
                "status": ProviderStatus.FAILED.value,
                "records_collected": 0,
                "message": safe_msg,
            }
            missing_providers.append(provider.value)
            warnings.append(safe_msg)
            return []

    async def _execute_pipeline(
        self,
        job_id: UUID,
        *,
        cancel_event: asyncio.Event,
        per_provider_timeout: float,
    ) -> None:
        async with self.session_factory() as session:
            job = await session.get(ExternalResearchJob, job_id)
            if job is None:
                return
            if job.status == ExternalResearchJobStatus.CANCELLED.value or cancel_event.is_set():
                return
            job.status = ExternalResearchJobStatus.RUNNING.value
            job.current_stage = "discovery"
            job.progress_pct = 15
            job.attempt_count += 1
            job.started_at = datetime.now(UTC)
            company = job.company_name
            industry = job.industry
            objective = job.objective
            comp_names = list(job.competitor_names_json or [])
            comp_urls = list(job.competitor_urls_json or [])
            opts = dict(job.options_json or {})
            org_id = job.organization_id
            actor_id = job.created_by_id
            await session.commit()

        provider_statuses: dict[str, Any] = {}
        missing_providers: list[str] = []
        warnings: list[str] = []
        collected: list[NormalizedSourceRecord] = []

        # Stage 1: Concurrent discovery (Tavily + SerpApi)
        stage1_tasks = []
        use_tavily = opts.get("use_tavily", True)
        use_serpapi = opts.get("use_serpapi", True)
        use_firecrawl = opts.get("use_firecrawl", True)
        use_newsapi = opts.get("use_newsapi", True)
        use_gemini = opts.get("use_gemini", True)

        if use_tavily:
            if self.registry.tavily.is_configured():
                stage1_tasks.append(
                    self._call_guarded(
                        self.registry.tavily.discover_competitors(
                            company_name=company,
                            industry=industry,
                            max_results=int(opts.get("max_search_results", 8)),
                            cancel_event=cancel_event,
                        ),
                        provider=ProviderName.TAVILY,
                        timeout_s=per_provider_timeout,
                        provider_statuses=provider_statuses,
                        missing_providers=missing_providers,
                        warnings=warnings,
                    )
                )
            else:
                provider_statuses[ProviderName.TAVILY.value] = {
                    "status": ProviderStatus.NOT_CONFIGURED.value,
                    "records_collected": 0,
                    "message": "TAVILY_API_KEY is not configured.",
                }
                missing_providers.append(ProviderName.TAVILY.value)

        if use_serpapi:
            if self.registry.serpapi.is_configured():
                stage1_tasks.append(
                    self._call_guarded(
                        self.registry.serpapi.discover_competitors(
                            company_name=company,
                            industry=industry,
                            num_results=int(opts.get("max_search_results", 8)),
                            cancel_event=cancel_event,
                        ),
                        provider=ProviderName.SERPAPI,
                        timeout_s=per_provider_timeout,
                        provider_statuses=provider_statuses,
                        missing_providers=missing_providers,
                        warnings=warnings,
                    )
                )
            else:
                provider_statuses[ProviderName.SERPAPI.value] = {
                    "status": ProviderStatus.NOT_CONFIGURED.value,
                    "records_collected": 0,
                    "message": "SERPAPI_API_KEY is not configured.",
                }
                missing_providers.append(ProviderName.SERPAPI.value)

        if stage1_tasks and not cancel_event.is_set():
            results_s1 = await asyncio.gather(*stage1_tasks)
            for batch in results_s1:
                collected.extend(batch)

        if cancel_event.is_set():
            await self._mark_cancelled(job_id, provider_statuses, missing_providers, warnings)
            return

        await self._update_progress(job_id, stage="crawling_and_news", progress_pct=45)

        # Stage 2: Concurrent website extraction (Firecrawl) + news monitoring (NewsAPI)
        stage2_tasks = []
        crawl_targets = _extract_candidate_urls(comp_urls, collected, max_urls=3)
        if use_firecrawl:
            if not self.registry.firecrawl.is_configured():
                provider_statuses[ProviderName.FIRECRAWL.value] = {
                    "status": ProviderStatus.NOT_CONFIGURED.value,
                    "records_collected": 0,
                    "message": "FIRECRAWL_API_KEY is not configured.",
                }
                missing_providers.append(ProviderName.FIRECRAWL.value)
            elif not crawl_targets:
                provider_statuses[ProviderName.FIRECRAWL.value] = {
                    "status": ProviderStatus.CONFIGURED.value,
                    "records_collected": 0,
                    "message": "No competitor URLs provided or discovered to crawl.",
                }
                warnings.append("Firecrawl skipped because no valid target URLs were available.")
            else:

                async def _scrape_all() -> list[NormalizedSourceRecord]:
                    out: list[NormalizedSourceRecord] = []
                    for target_url in crawl_targets:
                        if cancel_event.is_set():
                            break
                        try:
                            rec = await self.registry.firecrawl.scrape_page(
                                target_url,
                                competitor_name=comp_names[0] if len(comp_names) == 1 else None,
                                cancel_event=cancel_event,
                            )
                            out.append(rec)
                        except ProviderError as exc:
                            safe_err = redact_sensitive_text(exc.message)
                            warnings.append(f"firecrawl skipped {target_url}: {safe_err}")
                    return out

                stage2_tasks.append(
                    self._call_guarded(
                        _scrape_all(),
                        provider=ProviderName.FIRECRAWL,
                        timeout_s=per_provider_timeout,
                        provider_statuses=provider_statuses,
                        missing_providers=missing_providers,
                        warnings=warnings,
                    )
                )

        if use_newsapi:
            if self.registry.newsapi.is_configured():
                news_query = f'"{company}" OR "{industry}"'
                if comp_names:
                    joined = " OR ".join(f'"{c}"' for c in comp_names[:4])
                    news_query = f"({joined}) OR ({company} AND {industry})"
                stage2_tasks.append(
                    self._call_guarded(
                        self.registry.newsapi.search_news(
                            news_query,
                            lookback_days=int(
                                opts.get(
                                    "news_lookback_days",
                                    self.settings.newsapi_default_lookback_days,
                                )
                            ),
                            page_size=int(opts.get("max_news_items", 10)),
                            cancel_event=cancel_event,
                        ),
                        provider=ProviderName.NEWSAPI,
                        timeout_s=per_provider_timeout,
                        provider_statuses=provider_statuses,
                        missing_providers=missing_providers,
                        warnings=warnings,
                    )
                )
            else:
                provider_statuses[ProviderName.NEWSAPI.value] = {
                    "status": ProviderStatus.NOT_CONFIGURED.value,
                    "records_collected": 0,
                    "message": "NEWSAPI_API_KEY is not configured.",
                }
                missing_providers.append(ProviderName.NEWSAPI.value)

        if stage2_tasks and not cancel_event.is_set():
            results_s2 = await asyncio.gather(*stage2_tasks)
            for batch in results_s2:
                collected.extend(batch)

        if cancel_event.is_set():
            await self._mark_cancelled(job_id, provider_statuses, missing_providers, warnings)
            return

        # Stage 3: Deduplicate and persist attributed evidence records
        await self._update_progress(job_id, stage="persisting_evidence", progress_pct=70)
        deduped = deduplicate_sources(collected)

        async with self.session_factory() as session:
            # Remove prior attempt's rows cleanly only if retrying this exact job_id.
            existing_rows = (
                (
                    await session.execute(
                        select(ExternalResearchSource).where(
                            ExternalResearchSource.job_id == job_id
                        )
                    )
                )
                .scalars()
                .all()
            )
            seen_keys = {
                (r.canonical_url_hash, r.provider_name, r.source_type) for r in existing_rows
            }
            for rec in deduped:
                key = (rec.canonical_url_hash, rec.provider_name.value, rec.source_type)
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                session.add(
                    ExternalResearchSource(
                        organization_id=org_id,
                        job_id=job_id,
                        provider_name=rec.provider_name.value,
                        source_type=rec.source_type,
                        url=rec.url[:1000],
                        canonical_url_hash=rec.canonical_url_hash,
                        title=rec.title[:500],
                        source_domain=rec.source_domain,
                        source_publisher=rec.source_publisher,
                        competitor_name=rec.competitor_name,
                        search_query=rec.search_query,
                        rank_position=rec.rank_position,
                        snippet=rec.snippet,
                        normalized_content=rec.normalized_content,
                        content_sha256=rec.content_sha256,
                        verification_status=rec.verification_status,
                        published_at=rec.published_at,
                        collected_at=rec.collected_at,
                        metadata_json=rec.metadata,
                    )
                )
            await session.commit()

        # Stage 4: Gemini grounded intelligence synthesis + news summaries
        await self._update_progress(job_id, stage="synthesizing", progress_pct=85)
        analysis: dict[str, Any] = {
            "insufficient_evidence": len(deduped) == 0,
            "executive_summary": (
                "Insufficient collected external evidence to synthesize competitor intelligence."
                if not deduped
                else "Synthesis skipped because Gemini is disabled or not configured."
            ),
            "competitor_profiles": [],
            "feature_comparison_notes": [],
            "swot": {"strengths": [], "weaknesses": [], "opportunities": [], "threats": []},
            "market_positioning": [],
            "strategic_recommendations": [],
            "news_summaries": [],
            "evidence_gaps": [],
        }

        news_records = [r for r in deduped if r.provider_name == ProviderName.NEWSAPI]
        if use_gemini:
            if not self.registry.gemini.is_configured():
                provider_statuses[ProviderName.GEMINI.value] = {
                    "status": ProviderStatus.NOT_CONFIGURED.value,
                    "records_collected": 0,
                    "message": "GEMINI_API_KEY is not configured.",
                }
                missing_providers.append(ProviderName.GEMINI.value)
            elif not deduped:
                provider_statuses[ProviderName.GEMINI.value] = {
                    "status": ProviderStatus.CONFIGURED.value,
                    "records_collected": 0,
                    "message": (
                        "Skipped LLM call because zero external evidence records were collected."
                    ),
                }
                analysis["evidence_gaps"] = [
                    "No search, crawl, or news evidence was collected from configured providers."
                ]
            else:
                try:
                    analysis = await asyncio.wait_for(
                        self.registry.gemini.analyze_competitors(
                            company_name=company,
                            industry=industry,
                            objective=objective,
                            sources=deduped,
                            competitor_names=comp_names,
                        ),
                        timeout=per_provider_timeout,
                    )
                    news_summaries: list[dict[str, Any]] = []
                    if news_records:
                        news_summaries = await asyncio.wait_for(
                            self.registry.gemini.summarize_news_articles(news_records),
                            timeout=per_provider_timeout,
                        )
                    analysis["news_summaries"] = news_summaries
                    provider_statuses[ProviderName.GEMINI.value] = {
                        "status": ProviderStatus.AVAILABLE.value,
                        "records_collected": 1,
                        "message": "Grounded competitor analysis completed.",
                    }
                except (TimeoutError, ProviderError) as exc:
                    msg = (
                        f"gemini timed out after {per_provider_timeout:.0f}s."
                        if isinstance(exc, TimeoutError)
                        else redact_sensitive_text(exc.message)
                    )
                    provider_statuses[ProviderName.GEMINI.value] = {
                        "status": (
                            ProviderStatus.UNAVAILABLE.value
                            if isinstance(exc, TimeoutError)
                            else exc.provider_status.value
                        ),
                        "records_collected": 0,
                        "message": msg,
                    }
                    missing_providers.append(ProviderName.GEMINI.value)
                    warnings.append(msg)

        # Stage 5: Honest final status resolution (never fake completed when providers failed)
        unique_missing = list(dict.fromkeys(missing_providers))
        available_count = sum(
            1
            for meta in provider_statuses.values()
            if meta.get("status") == ProviderStatus.AVAILABLE.value
        )
        if available_count == 0 and not deduped:
            final_status = ExternalResearchJobStatus.FAILED.value
        elif unique_missing or warnings:
            final_status = ExternalResearchJobStatus.PARTIAL_SUCCESS.value
        else:
            final_status = ExternalResearchJobStatus.COMPLETED.value

        async with self.session_factory() as session:
            job = await session.get(ExternalResearchJob, job_id)
            if job is None:
                return
            if job.status == ExternalResearchJobStatus.CANCELLED.value:
                return
            job.status = final_status
            job.current_stage = "done"
            job.progress_pct = 100
            job.provider_status_json = provider_statuses
            job.missing_providers_json = unique_missing
            job.warnings_json = warnings
            job.analysis_json = analysis
            job.completed_at = datetime.now(UTC)
            if final_status == ExternalResearchJobStatus.FAILED.value:
                job.error_summary = (
                    "No external intelligence providers succeeded. "
                    "Configure API keys or inspect provider warnings."
                )
            await record_audit_event(
                session,
                organization_id=org_id,
                actor_user_id=actor_id,
                event_type="external_intelligence_job_finished",
                target_type="external_research_job",
                target_id=str(job.id),
                outcome=final_status,
                details={
                    "sources_collected": len(deduped),
                    "missing_providers": unique_missing,
                },
            )
            await session.commit()

    async def _update_progress(self, job_id: UUID, *, stage: str, progress_pct: int) -> None:
        async with self.session_factory() as session:
            job = await session.get(ExternalResearchJob, job_id)
            if job is not None and job.status == ExternalResearchJobStatus.RUNNING.value:
                job.current_stage = stage
                job.progress_pct = progress_pct
                await session.commit()

    async def _mark_cancelled(
        self,
        job_id: UUID,
        provider_statuses: dict[str, Any],
        missing_providers: list[str],
        warnings: list[str],
    ) -> None:
        async with self.session_factory() as session:
            job = await session.get(ExternalResearchJob, job_id)
            if job is not None:
                job.status = ExternalResearchJobStatus.CANCELLED.value
                job.current_stage = "cancelled"
                job.provider_status_json = provider_statuses
                job.missing_providers_json = list(dict.fromkeys(missing_providers))
                job.warnings_json = warnings
                job.completed_at = datetime.now(UTC)
                job.cancelled_at = job.cancelled_at or datetime.now(UTC)
                await session.commit()

    async def list_jobs(
        self,
        session: AsyncSession,
        user: User,
        *,
        organization_id: UUID,
        limit: int = 25,
    ) -> list[ExternalResearchJob]:
        await self.require_membership(session, user, organization_id, require_writer=False)
        rows = (
            (
                await session.execute(
                    select(ExternalResearchJob)
                    .where(ExternalResearchJob.organization_id == organization_id)
                    .order_by(desc(ExternalResearchJob.created_at))
                    .limit(max(1, min(100, limit)))
                )
            )
            .scalars()
            .all()
        )
        return list(rows)

    async def get_job_detail(
        self,
        session: AsyncSession,
        user: User,
        job_id: UUID,
    ) -> tuple[ExternalResearchJob, list[ExternalResearchSource]]:
        job = await session.get(ExternalResearchJob, job_id)
        if job is None:
            raise NotFoundError("Research job not found")
        await self.require_membership(session, user, job.organization_id, require_writer=False)
        sources = list(
            (
                await session.execute(
                    select(ExternalResearchSource)
                    .where(
                        ExternalResearchSource.job_id == job.id,
                        ExternalResearchSource.organization_id == job.organization_id,
                    )
                    .order_by(
                        ExternalResearchSource.provider_name.asc(),
                        ExternalResearchSource.rank_position.asc().nulls_last(),
                        ExternalResearchSource.collected_at.asc(),
                    )
                )
            )
            .scalars()
            .all()
        )
        return job, sources

    async def get_search_history(
        self,
        session: AsyncSession,
        user: User,
        *,
        organization_id: UUID,
        query: str | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        """Return genuine collected SERP snapshots; never claims trend from 1 timestamp."""
        await self.require_membership(session, user, organization_id, require_writer=False)
        stmt = select(ExternalResearchSource).where(
            ExternalResearchSource.organization_id == organization_id,
            ExternalResearchSource.provider_name == ProviderName.SERPAPI.value,
        )
        if query and query.strip():
            stmt = stmt.where(ExternalResearchSource.search_query == query.strip())
        rows = list(
            (
                await session.execute(
                    stmt.order_by(desc(ExternalResearchSource.collected_at)).limit(
                        max(1, min(200, limit))
                    )
                )
            )
            .scalars()
            .all()
        )
        buckets: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
        for r in rows:
            buckets[(r.search_query or "", r.url)].append(
                {
                    "rank_position": r.rank_position,
                    "title": r.title,
                    "collected_at": r.collected_at.isoformat(),
                    "job_id": str(r.job_id),
                }
            )
        series = []
        for (q, url), points in buckets.items():
            distinct_ts = {p["collected_at"] for p in points}
            series.append(
                {
                    "query": q,
                    "url": url,
                    "is_historical_trend": len(distinct_ts) >= 2,
                    "observations": points,
                }
            )
        return {
            "organization_id": str(organization_id),
            "total_snapshots": len(rows),
            "series": series,
        }

    @staticmethod
    def export_job(
        job: ExternalResearchJob,
        sources: list[ExternalResearchSource],
        *,
        fmt: str,
    ) -> tuple[bytes, str, str]:
        safe_slug = (
            "".join(c if c.isalnum() else "-" for c in job.company_name.lower()).strip("-")
            or "report"
        )
        norm_fmt = fmt.strip().lower()
        if norm_fmt == "markdown":
            md = _build_markdown_export(job, sources)
            return (
                md.encode("utf-8"),
                "text/markdown; charset=utf-8",
                f"{safe_slug}-intelligence.md",
            )
        if norm_fmt == "pdf":
            pdf = _build_pdf_export(job, sources)
            return pdf, "application/pdf", f"{safe_slug}-intelligence.pdf"
        import json

        payload = {
            "job": {
                "id": str(job.id),
                "organization_id": str(job.organization_id),
                "company_name": job.company_name,
                "industry": job.industry,
                "objective": job.objective,
                "status": job.status,
                "provider_status": job.provider_status_json,
                "missing_providers": job.missing_providers_json,
                "warnings": job.warnings_json,
                "analysis": job.analysis_json,
                "completed_at": job.completed_at.isoformat() if job.completed_at else None,
            },
            "sources": [
                {
                    "id": str(s.id),
                    "provider_name": s.provider_name,
                    "source_type": s.source_type,
                    "url": s.url,
                    "title": s.title,
                    "source_publisher": s.source_publisher,
                    "competitor_name": s.competitor_name,
                    "search_query": s.search_query,
                    "rank_position": s.rank_position,
                    "snippet": s.snippet,
                    "verification_status": s.verification_status,
                    "published_at": s.published_at.isoformat() if s.published_at else None,
                    "collected_at": s.collected_at.isoformat(),
                    "content_sha256": s.content_sha256,
                }
                for s in sources
            ],
        }
        return (
            json.dumps(payload, indent=2).encode("utf-8"),
            "application/json",
            f"{safe_slug}-intelligence.json",
        )
