# Phases 8–12 review findings (stacked branches 8 → 12)

Reviewer: Claude + Shagun. Governing docs: `Wardex-Blueprint-v2.md`, `industrial-vibe-coding-rules-v4.md`, `FIX-PLAN-FREEBUFF.md`, `PHASE7-REVIEW-FINDINGS.md`.
Read from the code at each branch tip. **Order of work:** (1) finish every item in `PHASE7-REVIEW-FINDINGS.md` on `feature/phase-7-fix`; (2) fix Phase 8 on `feature/phase-8-prep` after merging the fixed Phase 7 branch into it; (3) repeat for 9, 10, 11, 12 in order, each time merging the previous branch forward. **No history rewrites, no merges to `main`, push only.** For every phase, replace placeholder evidence with raw command output. Stop and report after Phase 12; stop earlier on any decision below.

CI check (done by reviewer): `ci.yml` was not weakened across the stack — the only changes are the branch trigger list and provider-neutral LLM env vars. Good.

## Decisions Shagun must answer (write each into `docs/decisions-pending.md`; implement nothing for it until answered)

- **D5** (from Phase 7, P7-4): free-text `root_cause` / `recommended_action` pass through the Guard when one claim survives.
- **D6 — Gate 3 cold start (P8-2).** Options: (a) shadow mode with human confirmation of outcomes, Gate 3 counts confirmed successes; (b) a clearly labelled synthetic seed history for demos; (c) both. Reviewer recommends (c).
- **D7 — Docker socket scope (P8-3).** Options: (a) restart only containers carrying a compose label such as `wardex.restartable=true`; (b) drop automatic restart and only emit a restart request. Reviewer recommends (a).
- **D8 — what chaos injection does (P11-1).** Reviewer recommends: a scenario drives a synthetic metric stream for the target service through the real ingestion path (anomalous error rate; steadily climbing memory), so detection → analysis → gates run end to end.

## Phase 8 — `feature/phase-8-prep`

- **P8-1 (bug in the safety gate).** `app/healing/service.py:54` calls `record_success(... success=True)` whenever the restart call did not raise; the comment admits "a 15-minute recovery check task would refine this". Blueprint §2.3 defines `remediations.success` as "service recovered within 15 minutes". As written, Gate 3 counts restarts that did not error, not recoveries, so history that proves nothing opens the gate. **Fix:** leave `success` NULL after execution; add a Celery task scheduled ~15 minutes later (config value, R-38) that checks the service's recent metrics/anomaly state and then records success/failure and `recovery_time_seconds`; Gate 3 counts verified successes only. **Tests:** fake clock; recovered, not recovered, and task-never-ran cases.
- **P8-2 (design deadlock — D6).** `success=True` is written only after an execution, and execution needs `COUNT(success) >= MIN_HEALING_SUCCESSES`. Nothing else writes `success`, and `app/shared/seed.py::seed_demo_data` still raises `NotImplementedError`. The gate can never open on a fresh system. **Fix per D6.** Add a test that starts with an empty history and shows the documented path by which the first auto-execution becomes possible.
- **P8-3 (security — D7).** `docker-compose.yml:82` mounts `/var/run/docker.sock` into the worker (root-equivalent on the host), and `executor.py::_container_name_for_service` builds the target as `f"sentinelai-{service_name}"` from a user-controllable service name; a service named `postgres` maps to `sentinelai-postgres`. **Fix per D7.** Never derive container names from user input; use an allowlist/label. **Test:** a service named `postgres`, `redis`, `api` or `worker` never restarts an infrastructure container. Document the socket risk (R-65).
- **P8-4 (verify; likely bug).** `evaluate_and_execute` ends with `except Exception … db.rollback()`. If it shares a session/transaction with the diagnosis write, a healing error can discard the stored diagnosis. Confirm where `incident_analysis/tasks.py` commits relative to this call; run healing after the diagnosis commit, in its own transaction. **Test:** force `evaluate_gates` to raise and assert the incident, its claims and rejected claims are still stored.
- **P8-5 (data quality).** `link_incident_to_outcome` marks the most recent deployment in the prior 24 h as `incident` for any resolved incident, which will label unrelated deployments as causes and corrupt `author_incident_rate`. **Fix:** link only when the Guard-supported claims include a `recent_deployment` claim citing that deployment; otherwise leave `outcome` unchanged. **Tests:** both branches.
- **P8-6 (tests).** No test file for `executor.py`. No boundary tests visible: confidence exactly `CONFIDENCE_GATE_THRESHOLD`; successes exactly `MIN_HEALING_SUCCESSES` and one fewer. Add executor tests (restart ok / restart fails / unknown action; Docker client mocked). **Mutation acceptance:** change `>` to `>=` in Gate 1 and `>=` to `>` in Gate 3; each must fail a named test. Paste both failing outputs.
- **P8-7 (cross-phase).** Gate 1 reads Guard-derived confidence. While P7-1 (evidence ID mismatch) exists, valid claims are rejected, confidence is 0.0 and healing can never fire. Add one end-to-end test with the real prompt example string: diagnosis → confidence above gate → gates evaluated.
- **P8-8.** `docs/phase-8-evidence.md` is a placeholder. Replace with raw output.

## Phase 9 — `feature/phase-9-observability`

Structure matches the Blueprint (6 custom metrics in `app/shared/metrics.py`, one dashboard JSON, provisioning, `docker-compose.monitoring.yml`). Not yet verified at runtime.
- **P9-1.** Add `docs/phase-9-evidence.md`: raw `curl localhost:8000/metrics` showing all six series after a real ingest + deployment score + incident; Grafana screenshot is Shagun's job.
- **P9-2.** `test_metrics.py` must assert each of the six metrics actually increments from the code path that owns it (not just that the registry contains the names). Mutation: remove one `.inc()` call; a test must fail.

## Phase 10 — `feature/phase-10-security`

The branch adds only security headers (`app/shared/security_headers.py`, +50 lines, one test file). Blueprint §2.5 and rule R-92 require more. Missing:
- **P10-1.** `pip-audit` is not in CI (Blueprint A06); no Dependabot config. Add both.
- **P10-2.** No OWASP checklist. Add `docs/owasp-checklist.md`: A01–A10, each with the file/test that evidences it or an honest "not done" with a Tech Debt ID.
- **P10-3.** Invalid-token tests: expired, bad signature, `alg=none`, tampered payload, wrong key, refresh token reuse after rotation/blacklist, missing `Bearer`. Each asserts 401 with the contract's error code and no stack trace (R-59).
- **P10-4.** Rate limiting on every public endpoint (R-58), explicit CORS origins (R-57), input validation at the boundary (R-31): one test per item.
- **P10-5.** Secrets audit: history of `feature/phase-7-fix` contains a committed `.env` (removed in the tip commit). Record in the checklist that the credential was rotated, and review every `pragma: allowlist secret` and the `.secrets.baseline` diff with a justification per entry.

## Phase 11 — `feature/phase-11-performance-and-chaos`

- **P11-1 (blocking; D8).** `app/chaos/service.py::inject` only stores a dict entry and starts a timer. Nothing outside `app/chaos` reads chaos state (only the router is included in `main.py`). The docstring says the scenarios throttle `/chaos/inject` with 500s and grow a counter reported by `/metrics`; the code does neither. So both scenarios are no-ops and the Blueprint exit criterion "both chaos scenarios pass end-to-end" is unmet. **Fix per D8.** **Acceptance:** an integration test (fake LLM) that injects `high-error-rate`, observes an anomalous snapshot via the real ingestion path, an incident created, and the Guard/gates evaluated; the same for `memory-leak`. Correct the docstring to what the code does.
- **P11-2 (no load test).** R-80 and the Blueprint KPI (p95 < 200 ms for non-LLM endpoints) require a measured load test. `perf_metrics.py` is an in-process tracker, not a load test. Propose a tool for approval first (R-11), then add `scripts/load_test` and record measured p95 per endpoint, memory baseline (R-87) and an N+1 check (R-81) in `docs/phase-11-evidence.md`. Also confirm `perf_metrics` is wired to something; if not, wire it or delete it.
- **P11-3.** Chaos state lives in a module-level dict with `threading.Timer`; it breaks with more than one worker process or a restart. Use Redis with a TTL.
- **P11-4.** `docs/phase-11-evidence.md` lists commands but contains no output. Replace with raw output.

## Phase 12 — `feature/phase-12-demo-prep`

- **P12-1.** `app/shared/seed.py::seed_demo_data` still raises `NotImplementedError` with a stale "Phase 3 not built" note, so `make seed` fails. Implement it (dozens of rows, clearly marked synthetic) and delete the stale Tech Debt marker. Needed for D6(b) and for any demo.
- **P12-2.** `docs/demo-prep.md` says self-healing passes "after 3 successful gate evaluations". Gate 3 counts prior **verified successful remediations** for the same service, anomaly type and action. Rewrite after D6. The demo also lacks architecture overview and the deployment-risk segment from Blueprint §6.1.
- **P12-3.** The demo narrative, the "honest failure story", the v2 section and the Engineering Journal are Shagun's to write (R-76, R-50). Freebuff provides only a technical run book.
- **P12-4.** README badge "(Built, Phase 12)" and the "run in under 10 minutes" claim are unverified until Shagun times a clean clone. Do not assert it.
- **P12-5.** `make test` / `make lint` must use the container commands from `FIX-PLAN-FREEBUFF.md` §1 and be proven on a fresh clone.

## Definition of finished for this pass

Per phase: new tests that fail under the stated mutations, `docs/phase-N-evidence.md` with raw output only (pytest summary, flake8/isort/mypy exit codes, the mutation outputs), CI green. Shagun re-runs everything on his machine before any merge.
