"""Prompt builders for the three LLM call sites (Phase 7, 5.4/5.8).

Kept in their own module so the graph stays readable and so every prompt is
reviewable in one place. Two rules govern everything here:

1. The evidence is passed as JSON, and ONLY the fields in the bundle —
   no secrets, no API keys, no raw metric rows beyond the window the user
   already owns (5.5: "never send secrets or raw tokens in prompts").
2. Every prompt states the closed sets it may answer with. The model is
   still validated against those sets afterwards (analysis_schemas); the
   prompt is guidance, validation is enforcement.
"""

import json
from typing import Any, Optional

from app.incident_analysis.enums import (
    AnomalyType,
    ClaimDirection,
    ClaimMetric,
    ClaimType,
    RecommendedAction,
    Severity,
)
from app.incident_analysis.evidence import EvidenceBundle

_JSON_ONLY = (
    "Respond with a single JSON object and nothing else — no prose, no "
    "markdown fence, no explanation before or after it."
)


def _values(enum_cls: type) -> str:
    return ", ".join(member.value for member in enum_cls)  # type: ignore[attr-defined]


def coordinator_messages(bundle: EvidenceBundle) -> list[dict[str, str]]:
    """FAST model: classify the incident from the evidence summary."""
    system = (
        "You are the coordinator of an infrastructure incident pipeline. "
        "You classify the incident; you do not explain it or recommend fixes.\n"
        f"anomaly_type must be one of: {_values(AnomalyType)}.\n"
        f"severity must be one of: {_values(Severity)}.\n"
        'Shape: {"anomaly_type": "...", "severity": "..."}.\n' + _JSON_ONLY
    )
    user = (
        "Evidence summary for one incident:\n"
        + json.dumps(bundle.as_prompt_dict(), default=str)
        + "\n\nClassify it using the deviation_pct values against the baseline."
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def analysis_messages(bundle: EvidenceBundle) -> list[dict[str, str]]:
    """SMART model: one structured root-cause answer with cited claims."""
    system = (
        "You are an SRE analysing an infrastructure incident. Every causal "
        "claim you make must cite evidence ids that appear in the supplied "
        "evidence. A deterministic validator will delete any claim it cannot "
        "verify against that evidence, so uncited or invented claims are "
        "wasted output.\n"
        f"claim_type must be one of: {_values(ClaimType)}.\n"
        f"metric (only for metric claims) one of: {_values(ClaimMetric)}.\n"
        f"direction (only for metric claims) one of: {_values(ClaimDirection)}.\n"
        f"recommended_action must be one of: {_values(RecommendedAction)}.\n"
        "confidence is a number between 0 and 1 describing how strongly the "
        "cited evidence supports the root cause.\n"
        "Shape: {\n"
        '  "root_cause": "...",\n'
        '  "confidence": 0.0,\n'
        '  "recommended_action": "...",\n'
        '  "claims": [{"claim_type": "...", "statement": "...",\n'
        '              "evidence_ids": ["metric:1"], "metric": "cpu_percent",\n'
        '              "direction": "increase", "deployment_id": null,\n'
        '              "incident_id": null}]\n'
        "}\n" + _JSON_ONLY
    )
    user = "Evidence bundle:\n" + json.dumps(bundle.as_prompt_dict(), default=str)
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def repair_messages(
    messages: list[dict[str, str]], invalid_answer: str, error: str
) -> list[dict[str, str]]:
    """One correction turn after the model returned unusable JSON.

    The bad answer is included as the assistant turn so the model can see
    what it produced; the correction names the validation failure. One
    retry only — after that the pipeline uses the rule-based answer rather
    than looping on a model that cannot follow the shape (5.4).
    """
    return [
        *messages,
        {"role": "assistant", "content": invalid_answer[:4000]},
        {
            "role": "user",
            "content": (
                "That response failed validation: "
                + error[:500]
                + ". Return the corrected JSON object only, matching the "
                "required shape exactly."
            ),
        },
    ]


def postmortem_messages(
    incident: dict[str, Any], notes: Optional[str]
) -> list[dict[str, str]]:
    """Single postmortem call (5.8). Plain text out, one call, no JSON."""
    system = (
        "You write short, factual incident postmortems for engineers. Use "
        "plain text only. Cover: what happened, the evidence, the likely "
        "cause, and one concrete follow-up. recommended_action is only a "
        "proposal. Never say an action was performed or a service was "
        "restored unless remediation_records shows executed and success "
        "both true. Never invent details that are not in the record."
    )
    user = "Incident record:\n" + json.dumps(incident, default=str)
    if notes:
        user += "\n\nResolver notes:\n" + notes
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
