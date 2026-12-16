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

## D5 — free-text root cause and recommended action

**Answered by Shagun: keep the text, but mark it unverified.** The
narrative stays in the incident and is labelled `unverified_narrative`
when no Guard-supported claim backs it. Healing must read only
Guard-supported claims, never the narrative text.
Status: **implemented** — `AnalysisResult.narrative_unverified` is always
`True`; healing reads Guard-supported claims only.

## D6 — Gate 3 cold start

**Answered by Shagun: both options.**

1. Shadow mode: a remediation is recorded as a candidate and its outcome
   is confirmed by a human (or by the 15-minute recovery check), and
   Gate 3 counts only confirmed successes.
2. Labelled synthetic seed: `make seed` writes a demo history that is
   marked synthetic in the data, for demos only.
Status: **implemented** — recovery check decides `success`;
`app/shared/seed.py` writes labelled synthetic history.

## D7 — Docker socket scope

**Answered by Shagun: restart only labelled containers.** A container
may be restarted only when it carries a compose label such as
`wardex.restartable=true`. Container names are never derived from the
user-supplied service name. The socket risk is documented per R-65.
Status: **implemented** — restart only targets containers labelled
`wardex.restartable=true` + `wardex.service=<name>`.

## Phase 7 review items

`PHASE7-REVIEW-FINDINGS.md` is present in the repository. The Phase 7
review items (P7-1..P7-5) were closed in commit `2ee9f0f` on
`feature/phase-7-fix-2` and merged into `main` (PR #4). This note is
kept for history only.
