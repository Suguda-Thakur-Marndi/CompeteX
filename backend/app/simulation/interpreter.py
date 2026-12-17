"""Bounded AI interpretation layer for Phase 7 what-if simulation outcomes."""

from __future__ import annotations

import json
import logging
import re

from pydantic import BaseModel, Field

from app.agents.llm.provider import BaseModelProvider, LangChainModelProvider, ModelProviderError
from app.core.config import Settings
from app.models.simulation import (
    AssumptionSourceType,
    SimulationScenarioType,
    SimulationValueStatus,
)
from app.simulation.schemas import (
    SimulationAssumptionOut,
    SimulationBaselineOut,
    SimulationInterpretationOut,
    SimulationResultMetricOut,
)
from app.strategic_intelligence.evidence import redact_pii

logger = logging.getLogger(__name__)

_UNSUPPORTED_SIM_CLAIM_RE = re.compile(
    r"\b(guaranteed\s+roi|guaranteed\s+sales|guaranteed\s+revenue|"
    r"market\s+share\s+will|conversion\s+will\s+increase|"
    r"estimated\s+revenue\s+increase|proven\s+demand)\b",
    re.IGNORECASE,
)

SIMULATION_SYSTEM_PROMPT = """You are a principal competitive strategy analyst for CompeteX AI.
Strict rules:
1. Reference ONLY observed baseline facts, user assumptions, and exact Decimal numbers provided.
2. NEVER invent new numerical values, margins, conversion lifts, sales volumes, or market share.
3. Explicitly frame every simulated output as conditional on the stated user assumptions.
4. Highlight missing data, unavailable metrics, and confidence limitations honestly."""


class SimulationLLMOutput(BaseModel):
    """Strict structured narrative schema parsed from configured LLM provider."""

    summary: str = Field(max_length=1200)
    key_drivers: list[str] = Field(default_factory=list, max_length=6)
    tradeoffs: list[str] = Field(default_factory=list, max_length=6)
    evidence_gaps: list[str] = Field(default_factory=list, max_length=6)


class SimulationInterpreter:
    """Produces bounded narrative explanations over persisted deterministic run metrics."""

    def __init__(
        self,
        *,
        settings: Settings,
        model_provider: BaseModelProvider | None = None,
    ) -> None:
        self.settings = settings
        self.model_provider = model_provider or LangChainModelProvider(settings)

    def build_deterministic_explanation(
        self,
        *,
        scenario_name: str,
        scenario_type: SimulationScenarioType,
        baseline: SimulationBaselineOut,
        assumptions: list[SimulationAssumptionOut],
        results: list[SimulationResultMetricOut],
        warnings: list[str],
        fallback_note: str | None = None,
    ) -> SimulationInterpretationOut:
        """Build a grounded, zero-hallucination deterministic explanation template."""
        calc_metrics = [m for m in results if m.value_status != SimulationValueStatus.UNAVAILABLE]
        unavail_metrics = [
            m for m in results if m.value_status == SimulationValueStatus.UNAVAILABLE
        ]
        user_assumptions = [
            a for a in assumptions if a.source_type == AssumptionSourceType.USER_INPUT
        ]

        lead_desc = "No calculable numeric metrics were produced."
        if calc_metrics:
            lead = calc_metrics[0]
            val_part = (
                f"{lead.simulated_value} {lead.currency or ''}".strip()
                if lead.simulated_value is not None
                else (lead.display_value or "computed")
            )
            delta_part = (
                f" ({lead.percentage_difference}% change)" if lead.percentage_difference else ""
            )
            lead_desc = (
                f"Primary deterministic output ({lead.metric_label}): {val_part}{delta_part}."
            )

        summary = (
            f"Scenario '{scenario_name}' ({scenario_type.value}) evaluated using "
            f"{len(user_assumptions)} user assumption(s) against "
            f"{len(baseline.evidence_refs)} observed evidence reference(s). {lead_desc}"
        )

        key_drivers = [
            f"Assumption: {a.assumption_key} = {a.assumption_value}"
            + (f" {a.currency}" if a.currency else "")
            for a in user_assumptions[:4]
        ]
        if baseline.observed_price is not None:
            obs_lbl = f"{baseline.observed_price} {baseline.observed_currency or ''}".strip()
            key_drivers.append(f"Observed baseline: {obs_lbl}")

        tradeoffs: list[str] = []
        for m in calc_metrics[:3]:
            tradeoffs.append(f"{m.metric_label} [{m.value_status.value}]: {m.methodology}")

        evidence_gaps = list(
            dict.fromkeys(
                warnings
                + [f"{m.metric_label}: {m.display_value or 'Unavailable'}" for m in unavail_metrics]
            )
        )

        return SimulationInterpretationOut(
            summary=summary,
            key_drivers=key_drivers,
            tradeoffs=tradeoffs or ["All simulated outputs remain conditional on user inputs."],
            evidence_gaps=evidence_gaps[:6],
            ai_used=False,
            fallback_note=fallback_note,
        )

    async def interpret(
        self,
        *,
        scenario_name: str,
        scenario_type: SimulationScenarioType,
        baseline: SimulationBaselineOut,
        assumptions: list[SimulationAssumptionOut],
        results: list[SimulationResultMetricOut],
        warnings: list[str],
        use_ai: bool = True,
    ) -> SimulationInterpretationOut:
        """Invoke LLM strictly as explanatory layer; fall back safely on missing keys or errors."""
        det = self.build_deterministic_explanation(
            scenario_name=scenario_name,
            scenario_type=scenario_type,
            baseline=baseline,
            assumptions=assumptions,
            results=results,
            warnings=warnings,
        )
        if not use_ai or not results:
            return det

        payload = {
            "scenario_name": scenario_name,
            "scenario_type": scenario_type.value,
            "baseline_product": baseline.product_title,
            "observed_price": baseline.observed_price,
            "observed_currency": baseline.observed_currency,
            "peer_median_price": baseline.peer_median_price,
            "validated_peer_count": baseline.validated_peer_count,
            "user_assumptions": [
                {"key": a.assumption_key, "value": a.assumption_value, "currency": a.currency}
                for a in assumptions
                if a.source_type == AssumptionSourceType.USER_INPUT
            ],
            "calculated_results": [
                {
                    "metric_key": m.metric_key,
                    "label": m.metric_label,
                    "baseline": m.baseline_value,
                    "simulated": m.simulated_value,
                    "difference": m.difference_value,
                    "pct_diff": m.percentage_difference,
                    "status": m.value_status.value,
                }
                for m in results[:10]
            ],
            "warnings": warnings,
        }
        prompt = (
            "Explain this competitive simulation run cleanly without inventing numbers or claiming "
            f"guaranteed sales/conversion/market share:\n{json.dumps(payload)}"
        )

        try:
            resp = await self.model_provider.generate_structured(
                schema=SimulationLLMOutput,
                system_prompt=SIMULATION_SYSTEM_PROMPT,
                user_prompt=prompt,
                node_name="simulation_interpreter",
                temperature=0.0,
            )
            out: SimulationLLMOutput = resp.parsed
            combined = " ".join([out.summary, *out.key_drivers, *out.tradeoffs])
            if _UNSUPPORTED_SIM_CLAIM_RE.search(combined):
                logger.warning(
                    "Rejected unsupported simulation LLM claim; falling back to deterministic text."
                )
                det.fallback_note = (
                    "AI explanation rejected by causal-claim safeguard; deterministic text used."
                )
                return det
            return SimulationInterpretationOut(
                summary=redact_pii(out.summary, max_length=1200),
                key_drivers=[redact_pii(x, max_length=240) for x in out.key_drivers],
                tradeoffs=[redact_pii(x, max_length=240) for x in out.tradeoffs],
                evidence_gaps=[redact_pii(x, max_length=240) for x in out.evidence_gaps]
                or det.evidence_gaps,
                ai_used=True,
                ai_provider=resp.usage.provider,
                ai_model=resp.usage.model_name,
            )
        except ModelProviderError as exc:
            msg = redact_pii(str(exc), max_length=140)
            det.fallback_note = (
                f"AI explanation unavailable ({msg}); deterministic explanation used."
            )
            return det
        except Exception as exc:  # noqa: BLE001
            logger.exception("Unexpected error in simulation LLM interpretation")
            det.fallback_note = f"AI interpretation fallback triggered ({type(exc).__name__})."
            return det
