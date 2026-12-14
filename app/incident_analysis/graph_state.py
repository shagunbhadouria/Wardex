"""Typed state and injected dependencies for the LangGraph pipeline.

Split out of app.incident_analysis.graph so that file stays under the
300-line limit (R-16) while the graph itself stays readable.
"""

import time
from dataclasses import dataclass
from typing import Callable, Optional, TypedDict

from app.incident_analysis.analysis_schemas import AnalysisOutput, AnalysisResult
from app.incident_analysis.enums import AnalysisSource, AnalysisStage
from app.incident_analysis.evidence import EvidenceBundle
from app.incident_analysis.llm_client import LlmClient
from app.incident_analysis.repository import IncidentRepository
from app.shared.events import ANALYSIS_STATUS, publish_event


class AnalysisState(TypedDict, total=False):
    """Typed graph state. All keys optional so nodes return partial updates."""

    incident_id: Optional[str]
    evidence: EvidenceBundle
    anomaly_type: str
    severity: str
    output: AnalysisOutput
    source: AnalysisSource
    result: AnalysisResult


@dataclass
class GraphDeps:
    """Injected dependencies — no module-level globals, no hidden state."""

    llm: LlmClient
    deadline: float  # time.monotonic() value the pipeline must finish by
    repository: Optional[IncidentRepository] = None
    publish: Callable[[str, dict], bool] = publish_event

    def remaining_seconds(self) -> float:
        return self.deadline - time.monotonic()

    def emit_stage(self, stage: AnalysisStage, incident_id: Optional[str]) -> None:
        """Publishes one analysis_status transition; failure is non-fatal."""
        self.publish(
            ANALYSIS_STATUS,
            {"incident_id": incident_id, "stage": stage.value},
        )
