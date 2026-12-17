"""Module D: Tri-State Product Positioning & Feature Gap Analysis."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analytics.common import (
    build_validated_match_groups,
    ensure_utc,
    extract_product_rating,
    extract_warranty_info,
)
from app.models.agent_research import MatchValidationStatus, ProductMatchResult, QAStatus
from app.models.product import Product
from app.models.strategic_intelligence import FeaturePresenceState
from app.strategic_intelligence.confidence import compute_evidence_confidence
from app.strategic_intelligence.evidence import dedup_evidence, make_product_evidence
from app.strategic_intelligence.schemas import (
    CustomerNeedsReportOut,
    FeatureMatrixRow,
    PositioningRecommendationItem,
    ProductPositioningOut,
    TriStateCell,
)

POSITIONING_METHODOLOGY = (
    "Compares products aligned via validated ProductMatchResult equivalence groups (or fallback "
    "same-category listings explicitly tagged is_validated_match=False). Resolves every attribute "
    "into three strict states: 'present', 'explicitly_absent' (verified negation in source "
    "metadata), or 'unknown_not_observed' (omitted/uncollected). Missing specs are NEVER treated "
    "as proof of feature absence."
)

_EXPLICIT_NEGATIONS = {
    "false",
    "no",
    "none",
    "not included",
    "not_included",
    "absent",
    "unsupported",
    "not supported",
    "not_supported",
    "no warranty",
    "unavailable",
}

_STRUCTURED_ATTR_EXTRACTORS: list[tuple[str, str, str]] = [
    ("materials", "Materials", "materials"),
    ("material", "Materials", "materials"),
    ("dimensions", "Dimensions", "dimensions"),
    ("weight", "Weight / Form Factor", "dimensions"),
    ("compatibility", "Compatibility", "compatibility"),
    ("compatible_with", "Compatibility", "compatibility"),
    ("included_accessories", "Included Accessories", "accessories"),
    ("accessories", "Included Accessories", "accessories"),
    ("in_the_box", "Included Accessories", "accessories"),
]


class ProductPositioningAnalyzer:
    """Evaluates tri-state feature matrices and equivalence-gated positioning actions."""

    def __init__(self, *, stale_days: int = 30) -> None:
        self.stale_days = stale_days

    async def analyze(
        self,
        session: AsyncSession,
        *,
        organization_id: UUID,
        products: list[Product],
        customer_needs: CustomerNeedsReportOut | None = None,
        limit: int = 25,
    ) -> list[ProductPositioningOut]:
        """Build tri-state product positioning reports respecting match equivalence confidence."""
        if len(products) < 2:
            return []

        match_map = await build_validated_match_groups(session, organization_id)
        match_rows = list(
            (
                await session.execute(
                    select(ProductMatchResult).where(
                        ProductMatchResult.organization_id == organization_id,
                        ProductMatchResult.validation_status == MatchValidationStatus.MATCHED.value,
                        ProductMatchResult.qa_status != QAStatus.REJECTED.value,
                    )
                )
            )
            .scalars()
            .all()
        )
        conf_by_group: dict[str, list[Decimal]] = defaultdict(list)
        for mr in match_rows:
            g = match_map.get(mr.primary_product_id) or match_map.get(mr.matched_product_id)
            if g:
                conf_by_group[g].append(mr.match_confidence)

        complaints_by_product: dict[str, list[str]] = defaultdict(list)
        if customer_needs is not None:
            for item in customer_needs.recurring_complaints:
                for p_ref in item.affected_products:
                    pid = p_ref.get("product_id")
                    if pid:
                        complaints_by_product[pid].append(item.label)

        grouped: dict[str, list[Product]] = defaultdict(list)
        validated_keys: set[str] = set()
        for prod in products:
            mg = match_map.get(prod.id)
            if mg:
                grouped[mg].append(prod)
                validated_keys.add(mg)
            elif prod.category:
                grouped[f"category:{prod.category.strip().lower()}"].append(prod)

        groups: list[tuple[str, bool, float, list[Product]]] = []
        for gkey, items in grouped.items():
            if len(items) < 2:
                continue
            is_val = gkey in validated_keys
            if is_val:
                scores = conf_by_group.get(gkey, [])
                eq_conf = (
                    float(
                        (sum(scores, Decimal("0")) / Decimal(len(scores))).quantize(
                            Decimal("0.001")
                        )
                    )
                    if scores
                    else 0.85
                )
            else:
                # Same-category fallback without SKU/GTIN match carries lower equivalence
                eq_conf = 0.45
            groups.append((gkey, is_val, eq_conf, items))

        groups.sort(key=lambda g: (not g[1], -g[2], g[0]))
        results: list[ProductPositioningOut] = []

        for gkey, is_val, eq_conf, items in groups[:limit]:
            results.append(
                self._analyze_group(
                    comparison_key=gkey,
                    is_validated_match=is_val,
                    equivalence_confidence=eq_conf,
                    items=items,
                    complaints_by_product=complaints_by_product,
                )
            )
        return results

    def _analyze_group(
        self,
        *,
        comparison_key: str,
        is_validated_match: bool,
        equivalence_confidence: float,
        items: list[Product],
        complaints_by_product: dict[str, list[str]],
    ) -> ProductPositioningOut:
        product_cards: list[dict[str, Any]] = []
        all_feature_keys: dict[str, tuple[str, str]] = {}
        resolved_by_pid: dict[str, dict[str, TriStateCell]] = {}

        for p in items:
            pid = str(p.id)
            rating_val, rating_cnt = extract_product_rating(p)
            warranty = extract_warranty_info(p)
            product_cards.append(
                {
                    "product_id": pid,
                    "title": p.title,
                    "brand": p.brand,
                    "model_number": p.model_number,
                    "sku": p.sku,
                    "gtin": p.gtin,
                    "competitor_name": p.competitor.name if p.competitor else None,
                    "availability": p.availability,
                    "description_present": bool(p.description and len(p.description.strip()) >= 20),
                    "avg_rating": str(rating_val) if rating_val is not None else None,
                    "rating_count": rating_cnt,
                    "source_url": p.source_url,
                }
            )
            cells = _resolve_product_tri_state(p, warranty=warranty, rating_val=rating_val)
            resolved_by_pid[pid] = cells
            for key, (label, cat) in cells["__meta__"].items():  # type: ignore[index]
                all_feature_keys.setdefault(key, (label, cat))

        matrix: list[FeatureMatrixRow] = []
        shared_features: list[str] = []
        unique_by_pid: dict[str, list[str]] = {str(p.id): [] for p in items}
        explicit_gaps_by_pid: dict[str, list[str]] = {str(p.id): [] for p in items}
        unknown_by_pid: dict[str, list[str]] = {str(p.id): [] for p in items}
        recs: list[PositioningRecommendationItem] = []

        for attr_key, (label, cat) in sorted(
            all_feature_keys.items(), key=lambda kv: (kv[1][1], kv[1][0])
        ):
            row_cells: dict[str, TriStateCell] = {}
            present_pids: list[str] = []
            absent_pids: list[str] = []
            unknown_pids: list[str] = []

            for p in items:
                pid = str(p.id)
                cell = resolved_by_pid[pid].get(attr_key)
                if cell is None:
                    cell = TriStateCell(
                        state=FeaturePresenceState.UNKNOWN_NOT_OBSERVED,
                        display_value=None,
                        source_note="Attribute omitted in collected source metadata",
                    )
                row_cells[pid] = cell
                if cell.state == FeaturePresenceState.PRESENT:
                    present_pids.append(pid)
                elif cell.state == FeaturePresenceState.EXPLICITLY_ABSENT:
                    absent_pids.append(pid)
                    explicit_gaps_by_pid[pid].append(label)
                else:
                    unknown_pids.append(pid)
                    unknown_by_pid[pid].append(label)

            if len(present_pids) == len(items):
                gap_cls = "shared_present"
                shared_features.append(label)
            elif len(unknown_pids) == len(items):
                gap_cls = "all_unknown"
            elif absent_pids and present_pids:
                gap_cls = "explicit_gap"
            elif len(present_pids) == 1 and unknown_pids and not absent_pids:
                gap_cls = "partial_unknown"
            else:
                gap_cls = "differentiated"

            matrix.append(
                FeatureMatrixRow(
                    attribute_key=attr_key,
                    label=label,
                    category=cat,
                    cells_by_product=row_cells,
                    gap_classification=gap_cls,  # type: ignore[arg-type]
                )
            )

            # Positioning actions gated strictly on match validity & tri-state guarantees
            if len(present_pids) == 1 and len(items) >= 2:
                uniq_pid = present_pids[0]
                unique_by_pid[uniq_pid].append(label)
                if is_validated_match and len(recs) < 8:
                    p_obj = next(x for x in items if str(x.id) == uniq_pid)
                    recs.append(
                        PositioningRecommendationItem(
                            recommendation_type=(
                                "evaluate_complementary_bundle"
                                if cat == "accessories"
                                else "highlight_existing_advantage"
                            ),
                            target_product_id=uniq_pid,
                            target_product_title=p_obj.title,
                            attribute_label=label,
                            rationale=(
                                f"Verified attribute '{label}' "
                                f"({row_cells[uniq_pid].display_value}) is uniquely confirmed "
                                f"on {p_obj.title} within validated match group."
                            ),
                            confidence=equivalence_confidence,
                        )
                    )

            if is_validated_match and present_pids and absent_pids and len(recs) < 10:
                for gap_pid in absent_pids[:2]:
                    p_obj = next(x for x in items if str(x.id) == gap_pid)
                    recs.append(
                        PositioningRecommendationItem(
                            recommendation_type="address_explicit_feature_gap",
                            target_product_id=gap_pid,
                            target_product_title=p_obj.title,
                            attribute_label=label,
                            rationale=(
                                f"Source explicitly reports '{label}' as absent on {p_obj.title} "
                                "while verified comparable peer listing confirms presence."
                            ),
                            confidence=equivalence_confidence,
                        )
                    )

            if present_pids and unknown_pids and len(recs) < 12:
                unk_pid = unknown_pids[0]
                p_obj = next(x for x in items if str(x.id) == unk_pid)
                recs.append(
                    PositioningRecommendationItem(
                        recommendation_type="clarify_product_description",
                        target_product_id=unk_pid,
                        target_product_title=p_obj.title,
                        attribute_label=label,
                        rationale=(
                            f"Attribute '{label}' is unknown/unobserved on {p_obj.title} while "
                            "peer documents it; enrich metadata rather than assuming absence."
                        ),
                        confidence=round(equivalence_confidence * 0.85, 3),
                    )
                )

        for p in items:
            pid = str(p.id)
            for comp_label in complaints_by_product.get(pid, [])[:2]:
                if len(recs) < 14:
                    recs.append(
                        PositioningRecommendationItem(
                            recommendation_type="investigate_recurring_complaint",
                            target_product_id=pid,
                            target_product_title=p.title,
                            attribute_label=comp_label,
                            rationale=(
                                "Verified customer reviews show repeated negative mentions "
                                f"regarding '{comp_label}'."
                            ),
                            confidence=equivalence_confidence,
                        )
                    )

        eq_note = (
            f"Validated equivalent product cohort ({equivalence_confidence:.0%} confidence)."
            if is_validated_match
            else "Category-level comparison without SKU/GTIN match; verify equivalence."
        )
        limitations = [
            "Omitted source fields are unknown_not_observed and NEVER treated as absent.",
        ]
        if not is_validated_match:
            limitations.append(
                "Products lack validated ProductMatchResult linkage; confidence is < 0.50."
            )

        ev = dedup_evidence([make_product_evidence(p) for p in items], limit=8)
        conf = compute_evidence_confidence(
            sample_count=len(items),
            target_sample_count=3,
            match_confidence=Decimal(str(equivalence_confidence)),
            observed_timestamps=[ensure_utc(p.collected_at) for p in items],
            source_count=len({p.source_id for p in items}),
            stale_days=self.stale_days,
            extra_limitations=limitations,
        )

        return ProductPositioningOut(
            comparison_key=comparison_key,
            title=f"{items[0].title[:80]} positioning ({len(items)} products)",
            equivalence_confidence=equivalence_confidence,
            is_validated_match=is_validated_match,
            equivalence_note=eq_note,
            products=product_cards,
            feature_matrix=matrix,
            shared_features=shared_features,
            unique_features_by_product=unique_by_pid,
            explicit_gaps_by_product=explicit_gaps_by_pid,
            unverified_attributes_by_product=unknown_by_pid,
            positioning_recommendations=recs,
            confidence=conf,
            evidence_refs=ev,
            limitations=list(dict.fromkeys(conf.limiting_factors)),
            methodology=POSITIONING_METHODOLOGY,
        )


def _classify_raw_value(value: Any, *, note: str) -> TriStateCell:
    if value is None:
        return TriStateCell(
            state=FeaturePresenceState.UNKNOWN_NOT_OBSERVED,
            display_value=None,
            source_note="Attribute omitted in source record",
        )
    if isinstance(value, bool):
        if value:
            return TriStateCell(
                state=FeaturePresenceState.PRESENT, display_value="Yes", source_note=note
            )
        return TriStateCell(
            state=FeaturePresenceState.EXPLICITLY_ABSENT,
            display_value="Explicitly absent (false)",
            source_note=note,
        )
    text = (
        ", ".join(str(x).strip() for x in value if str(x).strip())
        if isinstance(value, list)
        else str(value).strip()
    )
    if not text:
        return TriStateCell(
            state=FeaturePresenceState.UNKNOWN_NOT_OBSERVED,
            display_value=None,
            source_note="Empty attribute value in source record",
        )
    if text.lower() in _EXPLICIT_NEGATIONS:
        return TriStateCell(
            state=FeaturePresenceState.EXPLICITLY_ABSENT,
            display_value=f"Explicitly absent ({text})",
            source_note=note,
        )
    return TriStateCell(
        state=FeaturePresenceState.PRESENT,
        display_value=text[:140],
        source_note=note,
    )


def _resolve_product_tri_state(
    product: Product,
    *,
    warranty: str | None,
    rating_val: Decimal | None,
) -> dict[str, Any]:
    specs = product.specifications if isinstance(product.specifications, dict) else {}
    raw = product.raw_attributes if isinstance(product.raw_attributes, dict) else {}
    out: dict[str, Any] = {}
    meta: dict[str, tuple[str, str]] = {}

    # Core positioning attributes
    core_checks: list[tuple[str, str, str, Any]] = [
        (
            "core:warranty",
            "Warranty",
            "warranty",
            warranty if warranty is not None else specs.get("warranty"),
        ),
        ("core:availability", "Availability", "availability", product.availability),
        (
            "core:rating",
            "Verified Rating",
            "reviews",
            str(rating_val) if rating_val is not None else None,
        ),
        (
            "core:description_clarity",
            "Detailed Description (>=20 chars)",
            "description",
            "Detailed description present"
            if product.description and len(product.description.strip()) >= 20
            else None,
        ),
    ]
    for key, label, cat, val in core_checks:
        meta[key] = (label, cat)
        out[key] = _classify_raw_value(val, note="Product core metadata")

    for spec_key, label, cat in _STRUCTURED_ATTR_EXTRACTORS:
        if spec_key in specs:
            akey = f"{cat}:{spec_key}"
            meta[akey] = (label, cat)
            out[akey] = _classify_raw_value(specs.get(spec_key), note=f"specifications.{spec_key}")
        elif spec_key in raw:
            akey = f"{cat}:{spec_key}"
            meta[akey] = (label, cat)
            out[akey] = _classify_raw_value(raw.get(spec_key), note=f"raw_attributes.{spec_key}")

    # Individual named features and explicit negations
    raw_absent = (
        specs.get("explicitly_absent_features") or raw.get("explicitly_absent_features") or []
    )
    if isinstance(raw_absent, list):
        for feat in raw_absent:
            ftext = str(feat).strip()
            if ftext:
                akey = f"feature:{ftext.lower()}"
                meta[akey] = (ftext, "feature")
                out[akey] = TriStateCell(
                    state=FeaturePresenceState.EXPLICITLY_ABSENT,
                    display_value="Explicitly absent",
                    source_note="Declared in explicitly_absent_features",
                )

    raw_feats = specs.get("features") or raw.get("featureList") or specs.get("tags")
    if isinstance(raw_feats, list):
        for feat in raw_feats[:12]:
            ftext = str(feat).strip()
            if ftext:
                akey = f"feature:{ftext.lower()}"
                meta[akey] = (ftext, "feature")
                out[akey] = TriStateCell(
                    state=FeaturePresenceState.PRESENT,
                    display_value="Included",
                    source_note="Declared in product features",
                )
    elif isinstance(raw_feats, str) and raw_feats.strip():
        for part in raw_feats.split(",")[:12]:
            ftext = part.strip()
            if ftext:
                akey = f"feature:{ftext.lower()}"
                meta[akey] = (ftext, "feature")
                out[akey] = TriStateCell(
                    state=FeaturePresenceState.PRESENT,
                    display_value="Included",
                    source_note="Declared in product features",
                )

    for k, v in sorted(specs.items()):
        if k in {
            "features",
            "tags",
            "explicitly_absent_features",
            "warranty",
            "warranty_info",
            "warrantyDuration",
            "guarantee",
        } or any(k == s[0] for s in _STRUCTURED_ATTR_EXTRACTORS):
            continue
        akey = f"spec:{str(k).lower()}"
        meta[akey] = (str(k), "specification")
        out[akey] = _classify_raw_value(v, note=f"specifications.{k}")

    out["__meta__"] = meta
    return out
