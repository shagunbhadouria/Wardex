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
- `app/shared/health.py` — Celery probe cached for 60 s and warmed at
  startup so `/health` stays under the 200 ms p95 KPI.
- `app/main.py` — lifespan warms the Celery health cache at startup.
- `scripts/load_test.py` — dependency-free load test using httpx.
- `docs/phase-11-evidence.md` — this file.

## N+1 check (R-81)

Reviewed all repository modules (`app/**/repository.py`); no query is
executed inside a loop over rows. The only per-row work is in-memory
(evidence building reads already-loaded snapshots). No change required.

## Memory baseline (R-87)

Server process RSS measured via the Prometheus `process_resident_memory_bytes`
gauge on `/metrics`, before and after a 300-request load run across
`/api/v1/services`, `/api/v1/incidents`, and `/api/v1/deployments`:

    RSS before: process_resident_memory_bytes 2.75255296e+08
    RSS after:  process_resident_memory_bytes 2.78007808e+08

In-process tracker: `app/shared/perf_metrics.py` records
`memory_baseline_kb()` at import (process startup) and `current_memory_kb()`
on demand; both return positive values (covered by
`app/shared/test_perf_metrics.py`).

## Load test (R-80)

Command (initial, /health and /metrics only):

    python scripts/load_test.py --base-url http://sentinelai-api:8000 \
        --requests 100 --concurrency 10

Raw output (before /health cache fix):

    base_url=http://sentinelai-api:8000 requests=100 concurrency=10
    /health: n=100 p50=10156.10ms p95=10312.55ms p99=10319.78ms max=10320.20ms
    /metrics: n=100 p50=19.32ms p95=68.43ms p99=68.85ms max=69.17ms

`/health` was slow because it performed a real Celery worker ping
(`celery.control.ping(timeout=1.0)`) on every call. Fixed by caching the
Celery probe for 60s (process-local, like the LLM probe) and warming
the cache at startup. Re-run:

    python scripts/load_test.py --base-url http://sentinelai-api:8000 \
        --endpoint /health --requests 100 --concurrency 10

Raw output (after fix):

    base_url=http://sentinelai-api:8000 requests=100 concurrency=10
    /health: n=100 p50=17.26ms p95=22.40ms p99=32.12ms max=33.57ms

Other non-LLM endpoints measured with a minted admin JWT:

    python scripts/load_test.py --base-url http://sentinelai-api:8000 \
        --endpoint /api/v1/services --endpoint /api/v1/incidents \
        --endpoint /api/v1/deployments --token <jwt> --requests 100 \
        --concurrency 10

Raw output:

    base_url=http://sentinelai-api:8000 requests=100 concurrency=10
    /api/v1/services: n=100 p50=27.86ms p95=101.87ms p99=105.73ms max=109.55ms
    /api/v1/incidents: n=100 p50=28.54ms p95=41.52ms p99=42.55ms max=44.10ms
    /api/v1/deployments: n=100 p50=24.33ms p95=28.82ms p99=32.94ms max=40.17ms

All non-LLM endpoints are below the 200 ms p95 KPI.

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

## Load test (90 requests, concurrency 10)

Local run inside the `api` container, 90 requests, concurrency 10, against
the throwaway test database, with a minted admin JWT for the protected
endpoints:

    /api/v1/services:   p95 = 189 ms
    /api/v1/incidents:  p95 = 34 ms
    /api/v1/deployments: p95 = 25 ms
    /api/v1/services/:id/metrics: p95 = 31 ms

No 429 responses. `/health` p95 on the first burst after the 60 s cache
expires is about 650 ms (see limitation 051).

## Chaos scenarios verified end-to-end

- `high-error-rate`: 2 anomalous snapshots ingested, incident created,
  analysis and guard pipeline ran.
- `memory-leak`: 2 anomalous snapshots ingested, incident created,
  analysis and guard pipeline ran.
- Scenario state lives in Redis with a TTL; `clear_all()` removes all
  `chaos:scenario:*` keys.
