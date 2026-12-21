"""LangGraph 3-node incident pipeline (Phase 7, 5.4).

    Coordinator -> Analysis -> Correlation Guard

Exactly three nodes (Blueprint v2 1.2/6.3: specialist fan-out was cut
because it adds latency and state-sync risk without adding accuracy at this
scale). Verified against the pinned `langgraph==1.3.3` API in this venv —
`StateGraph(schema)` / `add_node` / `set_entry_point` / `add_edge` /
`compile()` / `invoke(state)` all exist and behave as used here (R-61/62).

State is a TypedDict and every node returns a NEW partial state; no node
mutates the state object it receives. That keeps the graph debuggable and
makes the timeout fallback safe: a half-finished run leaves nothing behind
except the coordinator's classification, which it persisted deliberately.

The pipeline is wrapped in a wall-clock budget
(INCIDENT_ANALYSIS_TIMEOUT_SECONDS, default 55s) so Blueprint 1.5's "<60s"
holds even when a provider stalls; on timeout the rule-based answer is
used (5.4).
"""

import json
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from typing import Optional
from uuid import UUID

from langgraph.graph import END, StateGraph
from pydantic import ValidationError

from app.config import settings
from app.incident_analysis.analysis_schemas import (
    AnalysisOutput,
    AnalysisResult,
    CoordinatorOutput,
)
from app.incident_analysis.enums import (
    AnalysisSource,
    AnalysisStage,
    AnomalyType,
    IncidentStatus,
    Severity,
)
from app.incident_analysis.evidence import EvidenceBundle, top_metric_for
from app.incident_analysis.evidence_builder import classify_anomaly, classify_severity
from app.incident_analysis.graph_state import AnalysisState, GraphDeps
from app.incident_analysis.guard import apply_guard
from app.incident_analysis.llm_types import MODEL_ROLE_FAST, MODEL_ROLE_SMART, LlmError
from app.incident_analysis.prompts import (
    analysis_messages,
    coordinator_messages,
    repair_messages,
)
from app.incident_analysis.rule_based import analyse_with_rules, rule_based_result
from app.shared.logging import logger


def parse_json_object(text: str) -> dict:
    """Parses the model's JSON, tolerating a markdown fence.

    Providers differ: some honor `response_format`, some wrap the object in
    ```json fences anyway. Two strategies, then give up — the caller treats
    the ValueError as "malformed" and repairs once, then falls back. Never
    "best effort" beyond that: guessing at truncated JSON would fabricate
    an answer.
    """
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("```")[1] if "```" in cleaned[3:] else cleaned[3:]
        cleaned = cleaned.removeprefix("json").strip()
    try:
        parsed = json.loads(cleaned)
    except ValueError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("response contained no JSON object") from None
        parsed = json.loads(cleaned[start : end + 1])
    if not isinstance(parsed, dict):
        raise ValueError("response JSON was not an object")
    return parsed


def deterministic_classification(bundle: EvidenceBundle) -> CoordinatorOutput:
    """The non-LLM classification used when the coordinator call fails.

    Same functions the incident was originally created with, so a failed
    coordinator call can never leave the incident less classified than it
    already was at creation time.
    """
    latest = bundle.latest_snapshot()
    threshold_pct = settings.CORRELATION_GUARD_MIN_DEVIATION_PCT
    anomaly_type, _top_metric = classify_anomaly(latest, threshold_pct)
    _metric, deviation_pct = top_metric_for(latest)
    return CoordinatorOutput(
        anomaly_type=AnomalyType(anomaly_type),
        severity=Severity(classify_severity(latest, deviation_pct)),
    )


def _coordinator_node(deps: GraphDeps, state: AnalysisState) -> dict:
    bundle = state["evidence"]
    incident_id = state.get("incident_id")
    deps.emit_stage(AnalysisStage.COORDINATOR, incident_id)

    classification = deterministic_classification(bundle)
    try:
        result = deps.llm.complete(
            stage=AnalysisStage.COORDINATOR.value,
            incident_id=UUID(incident_id) if incident_id else None,
            model_role=MODEL_ROLE_FAST,
            messages=coordinator_messages(bundle),
            json_mode=True,
            timeout_seconds=deps.remaining_seconds(),
        )
        classification = CoordinatorOutput(**parse_json_object(result.text))
    except (LlmError, ValueError, ValidationError, TypeError) as exc:
        # Expected, handled degradation (R-95) — logged with the reason,
        # never silently swallowed (R-41).
        logger.warn(
            "incident_analysis.coordinator_fallback",
            incident_id=incident_id,
            error=str(exc),
        )

    if deps.repository is not None and incident_id is not None:
        deps.repository.update_analysis(
            UUID(incident_id),
            status=IncidentStatus.ANALYZING.value,
            anomaly_type=classification.anomaly_type.value,
            severity=classification.severity.value,
        )
    return {
        "anomaly_type": classification.anomaly_type.value,
        "severity": classification.severity.value,
    }


def _request_analysis(
    deps: GraphDeps, bundle: EvidenceBundle, incident_id: Optional[str]
) -> AnalysisOutput:
    """SMART call + at most one repair retry (5.4)."""
    messages = analysis_messages(bundle)
    incident_uuid = UUID(incident_id) if incident_id else None
    result = deps.llm.complete(
        stage=AnalysisStage.ANALYZING.value,
        incident_id=incident_uuid,
        model_role=MODEL_ROLE_SMART,
        messages=messages,
        json_mode=True,
        timeout_seconds=deps.remaining_seconds(),
    )
    try:
        return AnalysisOutput(**parse_json_object(result.text))
    except (ValueError, ValidationError) as first_error:
        logger.warn(
            "incident_analysis.malformed_output",
            incident_id=incident_id,
            error=str(first_error),
        )
        repaired = deps.llm.complete(
            stage=AnalysisStage.ANALYZING.value,
            incident_id=incident_uuid,
            model_role=MODEL_ROLE_SMART,
            messages=repair_messages(messages, result.text, str(first_error)),
            json_mode=True,
            timeout_seconds=deps.remaining_seconds(),
        )
        return AnalysisOutput(**parse_json_object(repaired.text))


def _analysis_node(deps: GraphDeps, state: AnalysisState) -> dict:
    bundle = state["evidence"]
    incident_id = state.get("incident_id")
    deps.emit_stage(AnalysisStage.ANALYZING, incident_id)
    try:
        output = _request_analysis(deps, bundle, incident_id)
        source = AnalysisSource.LLM
    except (LlmError, ValueError, ValidationError) as exc:
        logger.warn(
            "incident_analysis.rule_based_fallback",
            incident_id=incident_id,
            error=str(exc),
        )
        output = analyse_with_rules(bundle)
        source = AnalysisSource.RULE_BASED
    return {"output": output, "source": source}


def _guard_node(deps: GraphDeps, state: AnalysisState) -> dict:
    bundle = state["evidence"]
    incident_id = state.get("incident_id")
    deps.emit_stage(AnalysisStage.VALIDATING, incident_id)
    result = apply_guard(
        bundle,
        state["output"],
        anomaly_type=state["anomaly_type"],
        severity=state["severity"],
        source=state.get("source", AnalysisSource.LLM),
    )
    logger.info(
        "incident_analysis.guard_completed",
        incident_id=incident_id,
        supported_claims=len(result.claims),
        rejected_claims=len(result.rejected_claims),
        rejection_reasons=[r.reason.value for r in result.rejected_claims],
        rejection_details=[r.detail[:120] for r in result.rejected_claims],
        confidence=result.confidence,
    )
    return {"result": result}


def build_analysis_graph(deps: GraphDeps):
    """Builds the compiled 3-node graph for these dependencies."""
    graph = StateGraph(AnalysisState)
    graph.add_node("coordinator", lambda state: _coordinator_node(deps, state))
    graph.add_node("analysis", lambda state: _analysis_node(deps, state))
    graph.add_node("correlation_guard", lambda state: _guard_node(deps, state))
    graph.set_entry_point("coordinator")
    graph.add_edge("coordinator", "analysis")
    graph.add_edge("analysis", "correlation_guard")
    graph.add_edge("correlation_guard", END)
    return graph.compile()


def run_incident_graph(
    deps: GraphDeps, *, bundle: EvidenceBundle, incident_id: Optional[str]
) -> tuple[AnalysisResult, bool]:
    """Runs the graph under the wall-clock budget.

    Returns (result, timed_out). On timeout or an unexpected pipeline
    error, the rule-based result is returned with timed_out=True — this is
    the documented degradation path, not an error being hidden: the reason
    is logged and the caller still persists a real diagnosis (R-95).
    """
    deterministic = deterministic_classification(bundle)
    initial: AnalysisState = {
        "incident_id": incident_id,
        "evidence": bundle,
        "anomaly_type": deterministic.anomaly_type.value,
        "severity": deterministic.severity.value,
    }
    compiled = build_analysis_graph(deps)
    budget = max(1.0, deps.remaining_seconds())
    pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="incident-graph")
    future = pool.submit(compiled.invoke, initial)
    try:
        final_state = future.result(timeout=budget)
    except FutureTimeout:
        # The worker thread cannot be killed mid-HTTP-call; it is abandoned
        # rather than awaited, and its own request timeout bounds its life.
        pool.shutdown(wait=False, cancel_futures=True)
        logger.error(
            "incident_analysis.timeout", incident_id=incident_id, budget=budget
        )
        return rule_based_result(bundle), True
    except Exception as exc:  # noqa: BLE001 — unexpected pipeline bug
        pool.shutdown(wait=False, cancel_futures=True)
        logger.error(
            "incident_analysis.pipeline_failed",
            incident_id=incident_id,
            error=str(exc),
        )
        return rule_based_result(bundle), True
    pool.shutdown(wait=False)

    result = final_state.get("result")
    if result is None:
        # Defensive, not expected: a graph that returns without a Guard
        # result must never be treated as a diagnosis.
        logger.error("incident_analysis.missing_result", incident_id=incident_id)
        return rule_based_result(bundle), True
    return result, False
