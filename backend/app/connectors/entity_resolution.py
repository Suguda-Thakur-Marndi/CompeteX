"""Deterministic cross-source product entity resolution with human review workflow."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any
from uuid import UUID

from app.connectors.contracts import MatchClassification
from app.models.product import Product

_WORD_RE = re.compile(r"[a-z0-9]{2,}")


@dataclass(frozen=True, slots=True)
class EntityMatchCandidate:
    """Proposed cross-source equivalence pair with strict identifier & conflict evidence."""

    primary_product_id: UUID
    candidate_product_id: UUID
    classification: MatchClassification
    confidence_score: Decimal
    matched_identifiers: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    evidence_summary: dict[str, Any] = field(default_factory=dict)
    methodology: str = "deterministic-entity-resolution-v1"


class CrossSourceEntityResolver:
    """Evaluates multi-source product equivalence without auto-merging title similarity."""

    @staticmethod
    def _clean_token(value: str | None) -> str:
        if not value:
            return ""
        return re.sub(r"[^a-z0-9]", "", value.strip().lower())

    @staticmethod
    def _title_jaccard(a: str, b: str) -> Decimal:
        ta = set(_WORD_RE.findall(a.lower()))
        tb = set(_WORD_RE.findall(b.lower()))
        if not ta or not tb:
            return Decimal("0.0000")
        score = Decimal(len(ta & tb)) / Decimal(len(ta | tb))
        return score.quantize(Decimal("0.0001"))

    def evaluate_pair(self, primary: Product, candidate: Product) -> EntityMatchCandidate:
        """Classify candidate equivalence, detect conflicts, and assign transparent confidence."""
        matched_ids: list[str] = []
        conflicts: list[str] = []

        p_gtin = self._clean_token(primary.gtin)
        c_gtin = self._clean_token(candidate.gtin)
        if p_gtin and c_gtin:
            if p_gtin == c_gtin:
                matched_ids.append(f"gtin:{primary.gtin}")
            else:
                conflicts.append(f"GTIN mismatch: {primary.gtin} vs {candidate.gtin}")

        p_brand = self._clean_token(primary.brand)
        c_brand = self._clean_token(candidate.brand)
        if p_brand and c_brand:
            if p_brand == c_brand:
                matched_ids.append(f"brand:{primary.brand}")
            else:
                conflicts.append(f"Brand mismatch: {primary.brand} vs {candidate.brand}")

        p_model = self._clean_token(primary.model_number)
        c_model = self._clean_token(candidate.model_number)
        if p_model and c_model:
            if p_model == c_model:
                matched_ids.append(f"model:{primary.model_number}")
            else:
                conflicts.append(
                    f"Model number mismatch: {primary.model_number} vs {candidate.model_number}"
                )

        p_sku = self._clean_token(primary.sku)
        c_sku = self._clean_token(candidate.sku)
        if p_sku and c_sku and p_sku == c_sku:
            matched_ids.append(f"sku:{primary.sku}")

        # Compare explicit specifications on overlapping keys
        p_specs = primary.specifications if isinstance(primary.specifications, dict) else {}
        c_specs = candidate.specifications if isinstance(candidate.specifications, dict) else {}
        shared_keys = set(p_specs.keys()) & set(c_specs.keys())
        spec_matches = 0
        for key in sorted(shared_keys):
            v1 = str(p_specs.get(key) or "").strip().lower()
            v2 = str(c_specs.get(key) or "").strip().lower()
            if not v1 or not v2:
                continue
            if v1 == v2:
                spec_matches += 1
            else:
                conflicts.append(f"Spec conflict '{key}': {v1} vs {v2}")

        title_sim = self._title_jaccard(primary.title, candidate.title)

        # Deterministic classification & confidence matrix
        has_gtin_conflict = any(c.startswith("GTIN mismatch") for c in conflicts)
        has_brand_conflict = any(c.startswith("Brand mismatch") for c in conflicts)
        has_model_conflict = any(c.startswith("Model number mismatch") for c in conflicts)

        if has_gtin_conflict or (has_brand_conflict and has_model_conflict):
            classification = MatchClassification.REJECTED
            confidence = Decimal("0.1000")
        elif p_gtin and c_gtin and p_gtin == c_gtin and not has_brand_conflict:
            classification = MatchClassification.EXACT_MATCH
            confidence = Decimal("0.9800") if not conflicts else Decimal("0.9000")
        elif (
            p_brand
            and c_brand
            and p_brand == c_brand
            and (
                (p_model and c_model and p_model == c_model) or (p_sku and c_sku and p_sku == c_sku)
            )
            and not conflicts
        ):
            classification = MatchClassification.STRONG_MATCH
            confidence = Decimal("0.8800")
        elif (matched_ids and title_sim >= Decimal("0.4000") and not has_brand_conflict) or (
            title_sim >= Decimal("0.6500") and not conflicts
        ):
            # IMPORTANT: Pure title similarity alone NEVER exceeds POSSIBLE_MATCH (requires review).
            classification = MatchClassification.POSSIBLE_MATCH
            base = Decimal("0.5500") + min(Decimal("0.2000"), title_sim * Decimal("0.25"))
            if conflicts:
                base = max(Decimal("0.3500"), base - Decimal("0.1500"))
            confidence = base.quantize(Decimal("0.0001"))
        else:
            classification = MatchClassification.UNVERIFIED
            confidence = min(Decimal("0.4500"), title_sim).quantize(Decimal("0.0001"))

        return EntityMatchCandidate(
            primary_product_id=primary.id,
            candidate_product_id=candidate.id,
            classification=classification,
            confidence_score=confidence,
            matched_identifiers=matched_ids,
            conflicts=conflicts,
            evidence_summary={
                "primary_source_id": str(primary.source_id),
                "candidate_source_id": str(candidate.source_id),
                "primary_url": primary.product_url,
                "candidate_url": candidate.product_url,
                "title_jaccard_similarity": str(title_sim),
                "spec_matches": spec_matches,
                "auto_merge_blocked": classification == MatchClassification.POSSIBLE_MATCH,
            },
        )

    def discover_candidates(
        self, products: list[Product], *, limit: int = 50
    ) -> list[EntityMatchCandidate]:
        """Generate prioritized candidate pairs across sources without duplicates."""
        results: list[EntityMatchCandidate] = []
        ordered = sorted(products, key=lambda p: (str(p.source_id), str(p.id)))
        n = len(ordered)
        for i in range(n):
            p1 = ordered[i]
            for j in range(i + 1, n):
                p2 = ordered[j]
                if p1.source_id == p2.source_id and p1.competitor_id == p2.competitor_id:
                    continue
                cand = self.evaluate_pair(p1, p2)
                if cand.classification != MatchClassification.UNVERIFIED or cand.conflicts:
                    results.append(cand)
        results.sort(key=lambda c: c.confidence_score, reverse=True)
        return results[:limit]
