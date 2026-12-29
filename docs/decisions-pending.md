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

Option 1 chosen. `realtime/`, `shared/events.py` and
`healing/repository.py` are retained. Phase 8 work on the
`healing/repository.py` write methods can proceed.

F5's "move out of the Phase 7 branch" item is therefore closed: the
files are kept on purpose, and each one has a line in
`docs/phase-7-scope.md`.

## D4 — dev branch

Using stacked `feature/phase-N-*` branches; no `dev` branch created.

## D5 — free-text root cause and recommended action

**Revised:** the stored/displayed `root_cause` is now built from the
validated structured fields of supported claims (metric, observed value,
baseline, deployment id, past incident id). The LLM's free-text
`root_cause` and each claim's `statement` are not checked by the Guard,
so they are not copied into the diagnosis. When no claim survives, the
no-cause / all-rejected text is used. `narrative_unverified` stays `True`
because claim statements and `recommended_action` remain unchecked. It is
not shown in the UI. Healing reads Guard-supported claims only.
Status: **implemented** — see `app/incident_analysis/root_cause.py` and the
Blueprint v2 §7.2 Decision Log row.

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

## D9 — 047 WebSocket token in API logs (approved and implemented)

**Cause (verified in the running container's uvicorn source):**
`/ws/dashboard` takes the JWT as `?token=` because browsers cannot set an
`Authorization` header on a WebSocket handshake. Uvicorn's WebSocket
handshake log line uses `get_path_with_query_string(scope)`, so each
accepted or rejected connection writes the full query string (including
the JWT) to the API log at INFO level.

**Approved design (implemented on `fix/demo-fixes-and-verification`):**

1. Move the access token out of the URL and into the
   `Sec-WebSocket-Protocol` handshake header. The browser calls
   `new WebSocket(url, ["wardex.token.<access_token>"])`; the server
   parses that subprotocol, validates the JWT before accepting, accepts
   with a short non-secret subprotocol (or no subprotocol), and never
   echoes the token. Uvicorn's handshake log line only includes the path,
   not headers, so the token no longer reaches the log.
2. Add defense in depth: redact `token=` and `refresh_token=` query values
   from the uvicorn access/error logger (custom logging filter) so any
   future query-string credential is also masked in logs.
3. No backward compatibility: the old `?token=` method is removed, not
   kept as a fallback. The approved conditions require that the server
   never echoes the token, accepts the fixed `wardex` subprotocol name
   only, keeps the `/ws/dashboard` URL unchanged, and still rejects
   missing, invalid, expired, and wrong-type tokens.
4. Tests: a valid subprotocol connects; a missing, invalid, expired or
   wrong-type token closes with 1008; a `?token=` connection is rejected;
   the redaction filter masks both query parameter names.

**Alternative considered:** connect first, then send the token in the first
JSON message (`{"type":"auth","token":...}`). Rejected as the default
because it keeps an unauthenticated socket open until the auth message or
a timeout; the subprotocol approach authenticates before `accept()`.

Status: **implemented** (approved by Shagun). The server accepts only the
fixed `wardex` subprotocol name in its reply, the frontend and smoke
script send `wardex` plus `wardex.token.<jwt>`, and uvicorn/root loggers
have the query-secret redaction filter.

## Phase 7 review items

`PHASE7-REVIEW-FINDINGS.md` is present in the repository. The Phase 7
review items (P7-1..P7-5) were closed in commit `2ee9f0f` on
`feature/phase-7-fix-2` and merged into `main` (PR #4). This note is
kept for history only.
