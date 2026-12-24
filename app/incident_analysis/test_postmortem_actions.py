from datetime import datetime, timezone
from uuid import uuid4

from app.incident_analysis.models import Incident
from app.incident_analysis.service import IncidentService


def _section(executed, success):
    return IncidentService._actions_section(
        [{"action_type": "container_restart", "executed": executed, "success": success}]
    )


def test_blocked_action_is_reported_as_not_executed():
    assert "container_restart: NOT executed" in _section(False, False)


def test_executed_outcomes_are_distinguished():
    assert "executed, succeeded" in _section(True, True)
    assert "executed, failed" in _section(True, False)
    assert "result not yet known" in _section(True, None)


def test_no_records():
    assert "No remediation action" in IncidentService._actions_section([])


def test_template_postmortem_uses_service_name_not_uuid():
    service_id = uuid4()
    incident = Incident(
        id=uuid4(),
        service_id=service_id,
        severity="high",
        anomaly_type="cpu_spike",
        detected_at=datetime.now(timezone.utc),
    )
    text = IncidentService._template_postmortem(incident, None, "payment-service")
    assert "Service: payment-service" in text
    assert str(service_id) not in text


def test_postmortem_record_carries_service_name_not_uuid():
    service_id = uuid4()
    incident = Incident(
        id=uuid4(),
        service_id=service_id,
        severity="high",
        anomaly_type="cpu_spike",
        detected_at=datetime.now(timezone.utc),
    )
    record = IncidentService._postmortem_record(incident, [], "payment-service")
    assert record["service"] == "payment-service"
    assert "service_id" not in record
