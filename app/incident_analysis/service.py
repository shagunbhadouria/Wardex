"""Service layer for incidents (Blueprint v2 3.2).

Routes validate input and delegate here; repositories own every SQL query
(R-48). Two things this layer owns that are genuinely business logic:

- GET /incidents/:id assembles the incident with its remediations, its LLM
  call log and the fingerprint-matched past incidents (2.4's contract).
- POST /incidents/:id/resolve generates the plain-text postmortem with ONE
  LLM call and a deterministic template fallback when the LLM is
  unavailable (R-95) — a resolved incident must always end up with a
  postmortem, never a 500.
"""

from datetime import datetime, timezone
from typing import Any, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.deployment_risk.repository import DeploymentRepository
from app.healing.repository import RemediationRepository
from app.incident_analysis.enums import AnalysisStage, IncidentStatus
from app.incident_analysis.llm_client import LlmClient
from app.incident_analysis.llm_log_repository import LlmCallLogRepository
from app.incident_analysis.llm_types import MODEL_ROLE_SMART, LlmError
from app.incident_analysis.models import Incident
from app.incident_analysis.prompts import postmortem_messages
from app.incident_analysis.repository import IncidentRepository
from app.services.repository import ServiceRepository
from app.shared.errors import ConflictError, NotFoundError
from app.shared.logging import logger


class IncidentService:
    """Business logic for listing, detailing and resolving incidents."""

    def __init__(self, db: Session, llm_client: Optional[LlmClient] = None) -> None:
        self.db = db
        self.repo = IncidentRepository(db)
        self.remediations = RemediationRepository(db)
        self.llm_logs = LlmCallLogRepository(db)
        # Injectable so endpoint tests never make a real LLM call (R-102).
        self._llm_client = llm_client

    # -- reads ---------------------------------------------------------

    def list_incidents(
        self, status: Optional[str], severity: Optional[str], limit: int
    ) -> tuple[list[Incident], int]:
        return (
            self.repo.list_all(status=status, severity=severity, limit=limit),
            self.repo.count_all(status=status, severity=severity),
        )

    def get_incident_or_404(self, incident_id: UUID) -> Incident:
        incident = self.repo.get_by_id(incident_id)
        if incident is None:
            raise NotFoundError(message=f"Incident {incident_id} not found.")
        return incident

    def get_detail(self, incident_id: UUID) -> dict[str, Any]:
        incident = self.get_incident_or_404(incident_id)
        return {
            "incident": incident,
            "remediations": [
                {
                    "id": str(remediation.id),
                    "action_type": remediation.action_type,
                    # BUG-013: expose the three-gate evaluation (R-100).
                    "gate1_passed": remediation.gate1_passed,
                    "gate2_passed": remediation.gate2_passed,
                    "gate3_passed": remediation.gate3_passed,
                    "executed": remediation.executed,
                    "success": remediation.success,
                    "executed_at": remediation.executed_at,
                }
                for remediation in self.remediations.list_for_incident(incident_id)
            ],
            "llm_calls": [
                {
                    "id": str(call.id),
                    "stage": call.stage,
                    "model": call.model,
                    "prompt_tokens": call.prompt_tokens,
                    "completion_tokens": call.completion_tokens,
                    "latency_ms": call.latency_ms,
                    "success": call.success,
                    "error_message": call.error_message,
                    "called_at": call.called_at,
                }
                for call in self.llm_logs.list_for_incident(incident_id)
            ],
            "similar_past": [
                {
                    "id": str(past.id),
                    "severity": past.severity,
                    "anomaly_type": past.anomaly_type,
                    "root_cause": past.root_cause,
                    "detected_at": past.detected_at,
                    "resolved_at": past.resolved_at,
                }
                for past in self._similar_past(incident)
            ],
        }

    def _similar_past(self, incident: Incident) -> list[Incident]:
        """Fingerprint filter — plain SQL, no embeddings (Blueprint 1.2)."""
        fingerprint: dict[str, Any] = dict(incident.fingerprint or {})
        anomaly_type: Any = (
            fingerprint.get("anomaly_type") or incident.anomaly_type
        )
        return self.repo.list_similar_past(
            service_id=incident.service_id,  # type: ignore[arg-type]  # TYPE-002
            anomaly_type=anomaly_type,
            time_bucket=fingerprint.get("time_bucket"),
            exclude_id=incident.id,  # type: ignore[arg-type]
        )

    # -- resolve -------------------------------------------------------

    def resolve(self, incident_id: UUID, notes: Optional[str]) -> tuple[Incident, str]:
        incident = self.get_incident_or_404(incident_id)
        if incident.status == IncidentStatus.RESOLVED.value:
            raise ConflictError(
                message=f"Incident {incident_id} is already resolved.",
                code="ALREADY_RESOLVED",
            )
        postmortem = self._postmortem(incident, notes)
        resolved = self.repo.resolve(
            incident_id,
            postmortem=postmortem,
            resolved_at=datetime.now(timezone.utc),
        )
        if resolved is None:  # pragma: no cover — row vanished mid-request
            raise NotFoundError(message=f"Incident {incident_id} not found.")
        # Phase 8/P8-5: write only a correlation, never "success". A
        # restart that later recovered the service does not prove the
        # deployment caused the incident. Resolve does not invent a row and
        # does not guess: it links only a deployment NAMED by a
        # Guard-supported `recent_deployment` claim. The Guard only checked
        # that the deployment exists in the lookback window, so this link
        # means correlation, not proven causation.
        try:
            self._correlate_named_deployment(incident, incident_id)
        except Exception as exc:  # noqa: BLE001 — resolve must not fail on this
            logger.error("incident.outcome_write_failed", error=str(exc))
        logger.info(
            "incident.resolved",
            incident_id=str(incident_id),
            postmortem_chars=len(postmortem),
        )
        return resolved, postmortem

    def _correlate_named_deployment(
        self, incident: Incident, incident_id: UUID
    ) -> None:
        """Link a deployment named by a supported claim, or write nothing.

        Correlation only: the Guard checks that the deployment exists in
        the lookback window, not that it caused the incident. If no
        supported `recent_deployment` claim names a deployment, no outcome
        row is written (never a guessed "success" or a random recent row).
        """
        raw_claims: Any = incident.supported_claims
        claims: list[Any] = raw_claims or []
        for claim in claims:
            if not isinstance(claim, dict):
                continue
            if claim.get("claim_type") != "recent_deployment":
                continue
            deployment_id = claim.get("deployment_id")
            if not deployment_id:
                continue
            linked = DeploymentRepository(self.db).link_incident_to_outcome(
                service_id=incident.service_id,  # type: ignore[arg-type]
                detected_at=incident.detected_at,
                incident_id=incident_id,
                outcome="incident",
                deployment_id=str(deployment_id),
            )
            if linked is not None:
                logger.info(
                    "incident.deployment_correlated",
                    incident_id=str(incident_id),
                    deployment_id=str(deployment_id),
                )
            return

    def _postmortem(self, incident: Incident, notes: Optional[str]) -> str:
        """One LLM call, template fallback on any LLM failure (5.8)."""
        client = self._llm_client or LlmClient(self.db)
        actions = [
            {
                "action_type": row.action_type,
                "executed": row.executed,
                "success": row.success,
            }
            for row in self.remediations.list_for_incident(
                incident.id  # type: ignore[arg-type]
            )
        ]
        service = ServiceRepository(self.db).get_by_id(
            incident.service_id  # type: ignore[arg-type]
        )
        service_name = (
            str(service.name)
            if service is not None and service.name
            else "unknown service"
        )
        # Written by code, not the LLM: what was actually done (BUG-049).
        footer = self._actions_section(actions)
        try:
            result = client.complete(
                stage=AnalysisStage.POSTMORTEM.value,
                incident_id=incident.id,  # type: ignore[arg-type]
                model_role=MODEL_ROLE_SMART,
                messages=postmortem_messages(
                    self._postmortem_record(incident, actions, service_name), notes
                ),
                json_mode=False,
            )
        except LlmError as exc:
            logger.warn(
                "incident.postmortem_fallback",
                incident_id=str(incident.id),
                error=str(exc),
            )
            return self._template_postmortem(incident, notes, service_name) + footer
        text = result.text.strip()
        if not text:
            logger.warn("incident.postmortem_empty", incident_id=str(incident.id))
            return self._template_postmortem(incident, notes, service_name) + footer
        return text + footer

    @staticmethod
    def _actions_section(actions: list[dict[str, Any]]) -> str:
        lines = ["", "", "ACTIONS (from the remediation record)"]
        if not actions:
            lines.append("No remediation action was recorded.")
        for action in actions:
            if not action["executed"]:
                outcome = "NOT executed"
            elif action["success"] is None:
                outcome = "executed, result not yet known"
            elif action["success"]:
                outcome = "executed, succeeded"
            else:
                outcome = "executed, failed"
            lines.append(f"- {action['action_type']}: {outcome}")
        return "\n".join(lines)

    @staticmethod
    def _postmortem_record(
        incident: Incident, actions: list[dict[str, Any]], service_name: str
    ) -> dict[str, Any]:
        """Only fields a human already sees — no secrets, no raw payloads."""
        return {
            "incident_id": str(incident.id),
            "service": service_name,
            "severity": incident.severity,
            "anomaly_type": incident.anomaly_type,
            "root_cause": incident.root_cause,
            "confidence_score": incident.confidence_score,
            "recommended_action": incident.remediation_action,
            "remediation_records": actions,
            "detected_at": incident.detected_at,
            "fingerprint": incident.fingerprint,
        }

    @staticmethod
    def _template_postmortem(
        incident: Incident, notes: Optional[str], service_name: str
    ) -> str:
        lines = [
            "INCIDENT POSTMORTEM",
            f"Incident: {incident.id}",
            f"Service: {service_name}",
            f"Severity: {incident.severity}",
            f"Anomaly type: {incident.anomaly_type or 'unknown'}",
            f"Detected at: {incident.detected_at.isoformat()}",
            f"Root cause: {incident.root_cause or 'not established'}",
            f"Confidence: {incident.confidence_score}",
            (
                "Recommended action: "
                f"{incident.remediation_action or 'none recorded'}"
            ),
        ]
        if notes:
            lines.append(f"Resolver notes: {notes}")
        lines.append("Generated from the stored incident record (no LLM narrative).")
        return "\n".join(lines)
