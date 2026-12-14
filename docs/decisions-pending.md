# Decisions log (was: decisions pending Shagun's answer)

## D3 — Frontend / WebSocket scope (FIX-PLAN §4)

**Answered by Shagun: keep the WebSocket broadcast in Phase 7.**
The decision was already taken in an earlier chat. Recorded here
because the fix plan had it listed as still open.

What stays on the branch because of this decision:

- `app/realtime/*` and `app/shared/events.py`
- `app/main.py` includes `realtime_router`.
- `app/ingestion/tasks.py`, `app/deployment_risk/tasks.py`,
  `app/incident_analysis/tasks.py`, `app/incident_analysis/graph_state.py`
  emit events through `app.shared.events`.
- `app/healing/repository.py` (Phase 8 file) is imported by
  `app/incident_analysis/service.py` for the Gate 3 COUNT. It stays
  parked on this branch until Phase 8 review.

<<<<<<< HEAD
Option 1 chosen. `realtime/`, `shared/events.py` and
`healing/repository.py` are retained. Phase 8 work on the
`healing/repository.py` write methods can proceed.

F5's "move out of the Phase 7 branch" item is therefore closed: the
files are kept on purpose, and each one has a line in
`docs/phase-7-scope.md`.

## D4 — dev branch

Using stacked `feature/phase-N-*` branches; no `dev` branch created.
