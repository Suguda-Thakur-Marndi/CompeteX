"""Product Matching Agent node (joins Pricing and Review parallel branches)."""

from __future__ import annotations

import json
import re
from typing import Any

from app.agents.nodes.base import (
    AgentRuntime,
    begin_agent_run,
    enforce_execution_guards,
    finish_agent_run,
    invoke_structured_model,
)
from app.agents.prompts.matching import MATCHING_SYSTEM_PROMPT
from app.agents.schemas.product import (
    ProductMatchAssessment,
    ProductMatchingLLMOutput,
)
from app.agents.state import ResearchState
from app.agents.tools.market_tools import save_product_matches
from app.agents.tools.product_tools import read_product_observations
from app.models.agent_research import AgentRunStatus

_TOKEN_RE = re.compile(r"[a-z0-9]+")


async def run_matching_node(state: ResearchState, runtime: AgentRuntime) -> dict[str, Any]:
    """Compare products across competitors using GTIN/SKU/model/brand/specs and similarity."""
    ctx = runtime.tool_ctx
    agent_name = "Product Matching Agent"
    node_name = "matching"
    await enforce_execution_guards(runtime, state)

    run_id, started_mono = await begin_agent_run(
        runtime,
        agent_name=agent_name,
        node_name=node_name,
        attempt_number=1,
        current_task="Comparing GTIN, SKU, model numbers, brands, and specs across products",
        progress_percent=74,
        input_summary={"product_ids_count": len(state.get("product_ids") or [])},
    )

    usages = []
    try:
        products = await read_product_observations(
            ctx,
            product_ids=list(state.get("product_ids") or []) or None,
            limit=30,
        )
        candidate_pairs = _build_candidate_pairs(products)

        assessments: list[ProductMatchAssessment] = []
        matching_summary = (
            "Fewer than two products collected; no cross-product comparisons required."
        )

        if candidate_pairs:
            llm_out, usage = await invoke_structured_model(
                runtime,
                state,
                schema=ProductMatchingLLMOutput,
                system_prompt=MATCHING_SYSTEM_PROMPT,
                user_prompt=json.dumps(
                    {
                        "candidate_pairs": candidate_pairs[:15],
                    },
                    ensure_ascii=False,
                ),
                node_name=node_name,
                agent_name=agent_name,
                run_id=run_id,
            )
            usages.append(usage)
            matching_summary = llm_out.matching_summary

            pair_by_ids = {
                (p["primary"]["product_id"], p["secondary"]["product_id"]): p
                for p in candidate_pairs
            }
            seen_pairs: set[tuple[str, str]] = set()

            for item in llm_out.evaluations:
                key = (item.primary_product_id, item.matched_product_id)
                pair_meta = pair_by_ids.get(key)
                if pair_meta is None or key in seen_pairs:
                    continue
                seen_pairs.add(key)

                matched_ids = list(pair_meta["matched_identifiers"])
                differences = list(item.differences or pair_meta["differences"])
                status = item.validation_status
                confidence = item.match_confidence

                # Never treat name similarity alone as an identical product match
                if status == "matched" and not matched_ids:
                    status = "possible_match"
                    confidence = min(confidence, 0.65)
                    differences.append(
                        "Downgraded from matched: name similarity alone without "
                        "matching GTIN/SKU/model"
                    )

                qa_status = "verified" if (status == "matched" and matched_ids) else "needs_review"
                assessments.append(
                    ProductMatchAssessment(
                        primary_product_id=item.primary_product_id,
                        matched_product_id=item.matched_product_id,
                        match_confidence=confidence,
                        validation_status=status,
                        matched_identifiers=matched_ids,
                        differences=differences,
                        matching_explanation=item.matching_explanation,
                        qa_status=qa_status,
                    )
                )

            # Include deterministic pairs omitted by LLM so exact GTIN/SKU matches aren't lost
            for key, pair_meta in pair_by_ids.items():
                if key in seen_pairs or len(assessments) >= 20:
                    continue
                matched_ids = list(pair_meta["matched_identifiers"])
                if not matched_ids and pair_meta["title_similarity"] < 0.35:
                    continue
                status = "matched" if matched_ids else "possible_match"
                confidence = (
                    0.95
                    if any(m.startswith("gtin:") for m in matched_ids)
                    else (0.82 if matched_ids else round(pair_meta["title_similarity"] * 0.65, 3))
                )
                assessments.append(
                    ProductMatchAssessment(
                        primary_product_id=key[0],
                        matched_product_id=key[1],
                        match_confidence=confidence,
                        validation_status=status,
                        matched_identifiers=matched_ids,
                        differences=list(pair_meta["differences"]),
                        matching_explanation=(
                            f"Deterministic identifier comparison ({', '.join(matched_ids)})"
                            if matched_ids
                            else (
                                f"Supporting title similarity={pair_meta['title_similarity']:.2f} "
                                "without exact identifier match"
                            )
                        ),
                        qa_status="verified" if matched_ids else "needs_review",
                    )
                )

        await save_product_matches(ctx, assessments)

        await finish_agent_run(
            runtime,
            run_id=run_id,
            started_mono=started_mono,
            agent_name=agent_name,
            node_name=node_name,
            status=AgentRunStatus.COMPLETED,
            progress_percent=78,
            usages=usages,
            output_summary={
                "candidate_pairs": len(candidate_pairs),
                "matches_recorded": len(assessments),
            },
            current_task=f"Evaluated {len(assessments)} product comparison pair(s)",
        )

        prompt_tokens = sum(u.prompt_tokens for u in usages)
        completion_tokens = sum(u.completion_tokens for u in usages)
        total_tokens = sum(u.total_tokens for u in usages)
        cost_records = [
            str(u.estimated_cost_usd) for u in usages if u.estimated_cost_usd is not None
        ]

        return {
            "current_node": node_name,
            "progress_percent": 78,
            "iterations_used": 1,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
            "cost_records": cost_records,
            "node_statuses": {node_name: AgentRunStatus.COMPLETED.value},
            "product_matches": [a.model_dump() for a in assessments],
            "matching_summary": matching_summary,
            "agent_events": [
                {
                    "agent_name": agent_name,
                    "event_type": "completed",
                    "message": f"Recorded {len(assessments)} product match evaluation(s)",
                }
            ],
        }
    except Exception as exc:
        await finish_agent_run(
            runtime,
            run_id=run_id,
            started_mono=started_mono,
            agent_name=agent_name,
            node_name=node_name,
            status=AgentRunStatus.FAILED,
            progress_percent=74,
            usages=usages,
            error_message=str(exc),
        )
        raise


def _build_candidate_pairs(products: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Build deterministic product comparison pairs with identifier and similarity signals."""
    pairs: list[dict[str, Any]] = []
    n = len(products)
    if n < 2:
        return pairs

    for i in range(n):
        for j in range(i + 1, n):
            p1 = products[i]
            p2 = products[j]
            # Prefer cross-competitor/source/market comparisons; skip same external_id+source+market
            if (
                p1.get("source_key") == p2.get("source_key")
                and p1.get("external_id") == p2.get("external_id")
                and p1.get("country_code") == p2.get("country_code")
            ):
                continue

            matched_ids: list[str] = []
            differences: list[str] = []

            gtin1, gtin2 = _norm(p1.get("gtin")), _norm(p2.get("gtin"))
            if gtin1 and gtin2:
                if gtin1 == gtin2:
                    matched_ids.append(f"gtin:{gtin1}")
                else:
                    differences.append(f"GTIN mismatch ({gtin1} vs {gtin2})")

            sku1, sku2 = _norm(p1.get("sku")), _norm(p2.get("sku"))
            if sku1 and sku2:
                if sku1 == sku2:
                    matched_ids.append(f"sku:{sku1}")
                else:
                    differences.append(f"SKU mismatch ({sku1} vs {sku2})")

            brand1, brand2 = _norm(p1.get("brand")), _norm(p2.get("brand"))
            brand_match = bool(brand1 and brand2 and brand1 == brand2)
            if brand1 and brand2 and not brand_match:
                differences.append(f"Brand difference ({p1.get('brand')} vs {p2.get('brand')})")

            model1, model2 = _norm(p1.get("model_number")), _norm(p2.get("model_number"))
            if model1 and model2:
                if model1 == model2 and brand_match:
                    matched_ids.append(f"model:{model1}")
                elif model1 != model2:
                    differences.append(f"Model mismatch ({model1} vs {model2})")

            if p1.get("country_code") != p2.get("country_code"):
                differences.append(
                    f"Market difference ({p1.get('country_code')} vs {p2.get('country_code')})"
                )

            specs1 = p1.get("specifications") or {}
            specs2 = p2.get("specifications") or {}
            if (
                specs1.get("quantity")
                and specs2.get("quantity")
                and specs1.get("quantity") != specs2.get("quantity")
            ):
                differences.append(
                    f"Quantity/variant difference ({specs1.get('quantity')} "
                    f"vs {specs2.get('quantity')})"
                )

            sim = _jaccard_similarity(p1.get("title", ""), p2.get("title", ""))
            if matched_ids or sim >= 0.25:
                pairs.append(
                    {
                        "primary": _compact_product(p1),
                        "secondary": _compact_product(p2),
                        "matched_identifiers": matched_ids,
                        "brand_match": brand_match,
                        "title_similarity": round(sim, 3),
                        "differences": differences,
                    }
                )

    pairs.sort(
        key=lambda item: (len(item["matched_identifiers"]), item["title_similarity"]), reverse=True
    )
    return pairs[:15]


def _compact_product(prod: dict[str, Any]) -> dict[str, Any]:
    return {
        "product_id": prod["product_id"],
        "title": prod["title"],
        "brand": prod.get("brand"),
        "gtin": prod.get("gtin"),
        "sku": prod.get("sku"),
        "model_number": prod.get("model_number"),
        "country_code": prod.get("country_code"),
        "competitor_name": prod.get("competitor_name"),
        "source_key": prod.get("source_key"),
        "specifications": prod.get("specifications") or {},
    }


def _norm(value: Any) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip().lower()
    return cleaned or None


def _jaccard_similarity(text_a: str, text_b: str) -> float:
    tokens_a = set(_TOKEN_RE.findall(text_a.lower()))
    tokens_b = set(_TOKEN_RE.findall(text_b.lower()))
    if not tokens_a or not tokens_b:
        return 0.0
    return len(tokens_a & tokens_b) / len(tokens_a | tokens_b)
