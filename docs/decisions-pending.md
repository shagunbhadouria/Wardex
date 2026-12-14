# Decisions pending Shagun's answer

## D3 — Frontend / WebSocket scope (FIX-PLAN §4)

Phase 7 logic depends on `app/realtime/*` and `app/shared/events.py`:

- `app/main.py` includes `realtime_router`.
- `app/ingestion/tasks.py`, `app/deployment_risk/tasks.py`,
  `app/incident_analysis/tasks.py`, `app/incident_analysis/graph_state.py`
  import `publish_event` / event constants from `app.shared.events`.
- `app/incident_analysis/service.py` imports `RemediationRepository`
  from `app.healing.repository` (Phase 8 scope).

D3 — Resolved: Option 1 chosen — Keep WebSocket broadcast in Phase 7.

`realtime/`, `shared/events.py`, `healing/repository.py` retained in Phase 7 branch.

Phase 8 work (healing/repository.py write methods) can now proceed.

## D4 — dev branch

Using stacked `feature/phase-N-*` branches; no `dev` branch created.
"""