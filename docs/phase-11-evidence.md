# Phase 11 evidence (raw output)

Filled in after the canonical Docker test run. See Fix Plan §6.

## Scope

Blueprint §4.2 Phase 11: "Performance + Chaos. 2 chaos scenarios, not 3 — drop the deployment-risk chaos scenario, keep high-error-rate and memory-leak"
Blueprint §4.3 Week 7: "Security hardening, 2 chaos scenarios, demo prep | Both chaos scenarios pass end-to-end"
Rule R-80: Load test before calling it production-ready
Rule R-81: N+1 queries detected and fixed before merge
Rule R-87: Memory usage is measured

## Deliverables

- `app/chaos/service.py` — scenario injection service (high-error-rate, memory-leak), in-memory tracking, rejection of unknown scenarios
- `app/chaos/routes.py` — transport layer delegating to service; unknown scenario maps to HTTP 422 VALIDATION_ERROR
- `app/chaos/test_service.py` — 6 unit tests: inject both scenarios, reject unknown, status active, status expires, no scenario when not started
- `app/chaos/test_routes.py` — existing route tests (RBAC preserved); stub-route tests updated to assert real injection behavior
- `app/shared/perf_metrics.py` — p95 latency tracker for endpoints (Rule R-79) and memory-baseline measurement (Rule R-87)
- `app/shared/test_perf_metrics.py` — p95 computation tests, memory measurement tests

## Checks

- Docker test image: flake8 app --max-line-length=88 --extend-ignore=E203,W503, isort --check-only app, mypy app
- pytest app/chaos app/shared/test_perf_metrics.py --no-cov -q
- CI: GitHub Actions run on feature/phase-11-performance-and-chaos
