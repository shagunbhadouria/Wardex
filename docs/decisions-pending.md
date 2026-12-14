# Decisions pending Shagun's answer

## D3 — Frontend / WebSocket scope (FIX-PLAN §4)

Phase 7 logic depends on `app/realtime/*` and `app/shared/events.py`:

- `app/main.py` includes `realtime_router`.
- `app/ingestion/tasks.py`, `app/deployment_risk/tasks.py`,
  `app/incident_analysis/tasks.py`, `app/incident_analysis/graph_state.py`
  import `publish_event` / event constants from `app.shared.events`.
- `app/incident_analysis/service.py` imports `RemediationRepository`
  from `app.healing.repository` (Phase 8 scope).

Per FIX-PLAN F5, these were to be parked on their own branches and kept
off the Phase 7 branch. That cannot be done without breaking the Phase 7
pipeline, so they are retained here pending your decision on D3:

1. Keep WebSocket broadcast in Phase 7 (retain these files), or
2. Strip event publishing from the pipeline (no real-time UI in v1).

Until you answer, no Phase 8 work (healing/repository.py) is started.

## D4 — dev branch

Using stacked `feature/phase-N-*` branches; no `dev` branch created.
"""