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
