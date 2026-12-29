# Known limitations (open, not fixed)

Reported during the QA pass on `fix/qa-backend`. These are open
limitations, not fixed. Each item keeps its number for cross-reference
with the fix plan and the demo runbook.

## Open limitations

- 001 `/health` is unversioned (mounted at `/health`, not under `/api/v1`).
- 003 Webhook validates query params before the signature.
- 023 (unverified) LLM calls may continue after the time budget.
- 024 `anomaly_type` is `"unknown"` for most incidents, mostly from an
  empty baseline.
- 025 `pr_review_count` is always 0 on push webhooks; a push payload
  carries no review data.

- 031 An empty baseline rejects every metric claim.
- 032 That case is mislabelled `insufficient_deviation`.
- 033 pytest in live containers pollutes the DB and Prometheus.
- 034 `services.baseline_*` columns are never used.
- 036 Snapshots stored while the broker is down are never scored.
- 037 A DB outage returns a generic 500, not 503.
- 038 Rule-based `root_cause` text is garbled.
- 039 `llm_calls.error_message` returns raw provider error bodies.
- 040 Risk bars show global model feature importance, identical for
  every deployment; they are not the deployment's own contribution. The
  UI labels them as global model importance. `lines_changed` is
  estimated as `files_changed * 35` because push payloads carry no line
  diff stats, and `pr_review_count` is always 0.
- 041 A blank-name legacy service is listed and selected by default.
- 043 React unique-key warning in charts.

- 050 The outcome write in `resolve()` is dead code and its success logic
  is wrong.
- 051 `/health` p95 is about 650 ms on the first burst after the 60 s
  cache expires.

- 053 `chaos/inject` returns a random `scenario_id`, accepts unknown
  services, and keys state by scenario only.

- 056 `perf_metrics` keeps a window per raw path without limit; p95 raises
  on one sample.
- 057 The Celery worker never calls `setup_logging`.
- 058 Logout does not revoke the refresh token; refresh does not check
  `is_active`.
- 059 Healing metric adds a second series for executed actions, so sums
  over-count.
- 060 Concurrent creation of a same-named service can return 500.
- 061 API key is compared with `!=` instead of `hmac.compare_digest`.
- 062 `.env.example` has duplicate keys (verified).
- 063 The dashboard is blocked by CORS only when opened on
  `127.0.0.1:3000`.
- 071 A CPU-only spike to 97% was not flagged: the Isolation Forest
  score was about `-0.0036`, above the `-0.1` threshold. The threshold
  is not changed.
- 072 The postmortem is LLM-written and NOT validated by the Correlation
  Guard. Observed: it named "CPU and memory saturation" as the likely
  cause when CPU was 62%, and it suggested pod autoscaling although the
  project has no Kubernetes.

## Unverified (from review, not yet confirmed)

- 064 After a graph timeout the abandoned thread may share the DB session.
- 065 `config.py` defaults differ from `.env.example`; constants are
  duplicated between `config.py` and `constants.py`.
- 066 `GET /incidents` and `/deployments` limits and filters are not
  validated.
- 067 Duplicate classification code in `detection.py`; ingest fetches the
  service twice; `seed.py` uses `print()`.
- 068 An empty baseline still yields citable baseline evidence ids.
- 069 Weak tests: an always-true assertion in the evidence window test;
  the chaos inject test checks only that `scenario_id` exists.
- 070 `README.md` and `CHANGELOG.md` are stale (test count, phase
  status).

## Fixed (for reference)

- 029 Guard claims and rejection reasons are now stored (migration + API + panel).
- 042 Add has name and environment inputs, shows API errors, and refreshes the
  dashboard service list after a create.
- 044 Incident rows show the service name, detection time, and a short root
  cause; the anomaly/chaos label is no longer shown.
- 045 Incident panel shows supported/rejected claims from the stored data.
- 047 WebSocket token is no longer in the URL. The client sends it in the
  fixed `wardex.token.<jwt>` subprotocol, the server accepts with the fixed
  `wardex` name only, the old `?token=` method is removed, and a log filter
  redacts query-string tokens.
- 046 Healing gates are read from the API (remediation row), not only live events.
- 048 The saved postmortem is returned in incident detail and shown in the
  panel; postmortem text uses the service name, not its UUID.
- 049 The postmortem claimed an unexecuted restart had run.
- 052 A failed restart is no longer stored as executed=true.
- 054 Dashboard status badge follows the socket state.
- 055 Non-string LLM content is treated as unavailable, so the fallback runs.
- Task 1 (CI green): flake8, isort, and the missing model training step
  in CI are fixed (commit on `fix/qa-backend`).

## Also noted

- Health Celery status is cached 60 s.
- WebSocket token is checked only at connect.
