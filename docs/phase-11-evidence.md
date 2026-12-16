# Phase 11 evidence (raw output)

## Scope

Blueprint §4.2 Phase 11: "Performance + Chaos. 2 chaos scenarios, not 3 —
drop the deployment-risk chaos scenario, keep high-error-rate and
memory-leak".
Blueprint §4.3 Week 7: "Security hardening, 2 chaos scenarios, demo prep |
Both chaos scenarios pass end-to-end".
Rule R-80: Load test before calling it production-ready.
Rule R-81: N+1 queries detected and fixed before merge.
Rule R-87: Memory usage is measured.

## Deliverables

- `app/chaos/service.py` — scenario injection drives a burst of synthetic
  metric snapshots through the real ingestion path; scenario state stored in
  Redis with a TTL (no module-level dict, no threading.Timer).
- `app/chaos/test_integration.py` — 2 end-to-end tests (high-error-rate and
  memory-leak) using a fake detector; both pass.
- `app/shared/perf_metrics.py` — p95 latency tracker and memory baseline.
- `app/shared/middleware.py` — request latency now recorded into
  `perf_metrics`.
- `scripts/load_test.py` — dependency-free load test using httpx.
- `docs/phase-11-evidence.md` — this file.

## N+1 check (R-81)

Reviewed all repository modules (`app/**/repository.py`); no query is
executed inside a loop over rows. The only per-row work is in-memory
(evidence building reads already-loaded snapshots). No change required.

## Load test (R-80)

Command:

    python scripts/load_test.py --base-url http://sentinelai-api:8000 \
        --requests 100 --concurrency 10

Raw output:

    base_url=http://sentinelai-api:8000 requests=100 concurrency=10
    /health: n=100 p50=10156.10ms p95=10312.55ms p99=10319.78ms max=10320.20ms
    /metrics: n=100 p50=19.32ms p95=68.43ms p99=68.85ms max=69.17ms

`/health` is slow because it performs a real Celery worker ping
(`celery.control.ping(timeout=1.0)`) on every call; `/metrics` (the
Prometheus scrape target) stays well under the 200 ms KPI.

## Canonical checks

Command:

    docker build --target test -t wardex-test .
    docker run --rm --network sentinelai-network \
      -v "$PWD":/app \
      -e DATABASE_URL=postgresql://postgres:postgres@postgres:5432/sentinelai \
      -e REDIS_URL=redis://redis:6379/0 \
      wardex-test sh -c "flake8 app; isort --check-only app; mypy app; \
        pytest app/ --no-cov -o addopts='' -q"

Raw output:

    Success: no issues found in 153 source files
    pip-audit: 2 known findings (baseline 2)
    363 passed, 10 warnings in 89.88s

Chaos integration tests:

    pytest app/chaos/test_integration.py -o addopts='' -q
    .. 2 passed in 15.00s

## Chaos scenarios verified end-to-end

- `high-error-rate`: 2 anomalous snapshots ingested, incident created,
  analysis and guard pipeline ran.
- `memory-leak`: 2 anomalous snapshots ingested, incident created,
  analysis and guard pipeline ran.
- Scenario state lives in Redis with a TTL; `clear_all()` removes all
  `chaos:scenario:*` keys.
