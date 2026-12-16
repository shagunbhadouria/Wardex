# Phase 9 evidence (raw output only)

Branch `feature/phase-9-prep`, stacked on `main` after Phase 8 (PR #5).

## Container checks

    flake8=0
    isort=0
    Success: no issues found in 144 source files
    333 passed, 12 warnings in 74.25s (0:01:14)

## P9-2 mutation — remove the `record_anomaly` call in `app/ingestion/tasks.py`

    E       AssertionError: assert 0.0 == (0.0 + 1)
    E        +  where 0.0 = _val('sentinelai_anomalies_detected_total', {'service': 'metric-anomaly-90c1ef31-3bcf-4f69-b84b-4330feb1999e'})
    FAILED app/shared/test_metrics.py::test_confirmed_anomaly_increments_anomalies_detected
    1 failed, 7 passed, 2 warnings in 1.76s

Restored:

    8 passed, 2 warnings in 1.67s

## P9-1 live scrape: `curl localhost:8000/metrics`

Stack: `docker compose up -d --force-recreate sentinelai-api sentinelai-worker`
(SHA of this branch). Then:

1. `docker exec sentinelai-api python scripts/smoke_incident_analysis.py` — real
   metric ingest on the service `smoke-5006cb96`, real LLM diagnosis
   (confidence 0.99, action `container_restart`), gates evaluated.
2. Real XGBoost score of one new deployment in the worker:
   `SCORE_RESULT {"deployment_id": "70199588-b91f-40f0-a24c-75f2ebd43c9f", "status": "scored", "risk_score": "97.66"}`

    sentinelai_anomalies_detected_total{service="smoke-5006cb96"} 5.0
    sentinelai_anomalies_detected_total{service="unknown"} 0.0
    sentinelai_deployments_scored_total{risk_bucket="high"} 1.0
    sentinelai_deployments_scored_total{risk_bucket="unknown"} 0.0
    sentinelai_healing_actions_total{action="container_restart",executed="false",success="none"} 1.0
    sentinelai_healing_actions_total{action="unknown",executed="false",success="none"} 0.0
    sentinelai_incidents_total{severity="critical",status="open"} 1.0
    sentinelai_incidents_total{severity="unknown",status="open"} 0.0
    sentinelai_llm_call_duration_seconds_bucket{le="+Inf",stage="analyzing",success="true"} 1.0
    sentinelai_llm_call_duration_seconds_bucket{le="+Inf",stage="coordinator",success="true"} 1.0
    sentinelai_llm_call_duration_seconds_bucket{le="10.0",stage="analyzing",success="true"} 1.0
    sentinelai_llm_call_duration_seconds_bucket{le="10.0",stage="coordinator",success="true"} 1.0
    sentinelai_llm_call_duration_seconds_bucket{le="5.0",stage="coordinator",success="true"} 1.0
    sentinelai_llm_call_duration_seconds_count{stage="analyzing",success="true"} 1.0
    sentinelai_llm_call_duration_seconds_count{stage="coordinator",success="true"} 1.0
    sentinelai_llm_call_duration_seconds_sum{stage="analyzing",success="true"} 5.387
    sentinelai_llm_call_duration_seconds_sum{stage="coordinator",success="true"} 3.972
    sentinelai_metrics_ingested_total{service="smoke-5006cb96"} 20.0
    sentinelai_metrics_ingested_total{service="unknown"} 0.0

(Bucket lines with value 0.0 are left out above; the full raw curl printed
them. All six custom metrics have a non-zero series.)

### Problem found and fixed during this capture

The first live scrape showed only `sentinelai_metrics_ingested_total`
(the API process). The other five are incremented inside the Celery worker
process, and the default Prometheus registry is per-process, so Prometheus
never saw them. Fix: `PROMETHEUS_MULTIPROC_DIR` points at a shared volume
`prometheus_multiproc` mounted in both `sentinelai-api` and
`sentinelai-worker`, and `scrape_latest()` merges all processes with
`MultiProcessCollector`. Test:
`test_worker_metric_is_visible_to_the_api_scrape` (one process writes, a
second process scrapes and finds the series).

## P9-1 / P9-2 notes

- `test_metrics.py` now asserts each metric increases from its owning code
  path: ingest service, confirmed anomaly, incident creation, deployment
  scorer, LLM `_write_log`, healing gate evaluation and recovery verdict.
- Dashboard now has six panels; the sixth is Healing Actions.
## Grafana stack check (monitoring compose)

`docker compose -f docker-compose.monitoring.yml up -d` (Grafana on port 3002;
port 3001 was taken by another local app, so the mapping is now
`${GRAFANA_PORT:-3002}:3000`).

    GET localhost:3002/api/health -> {"database": "ok", "version": "11.0.0"}
    GET /api/search?type=dash-db -> [{"uid": "wardex-observability-dashboard", "title": "Wardex Observability"}]
    GET /api/datasources -> [('PostgreSQL', 'postgres:5432', False), ('Prometheus', 'http://prometheus:9090', True)]
    Prometheus target sentinelai-api:8000 -> health up

After a fresh smoke run (confidence 0.98), every dashboard expression returned
data from Prometheus:

    rate(sentinelai_metrics_ingested_total[1m])     -> smoke-81aecebb 0.36
    rate(sentinelai_anomalies_detected_total[2m])   -> smoke-81aecebb present
    sum by (status) (sentinelai_incidents_total)    -> open 2
    sentinelai_deployments_scored_total             -> high 1
    histogram_quantile p95 by stage                 -> coordinator 9.75, analyzing 29
    sum by (action, executed, success) healing      -> container_restart/executed=false/success=none 1

### Dashboard clean-up after review

- Every panel query now excludes the `unknown` zero-init series, e.g.
  `rate(sentinelai_metrics_ingested_total{service!="unknown"}[1m])`.
- Two infrastructure panels added: **API Process CPU (cores)** and **API Memory
  (resident MB)**, read from `process_cpu_seconds_total` and
  `process_resident_memory_bytes`. `scrape_latest()` adds `ProcessCollector`
  when the multiprocess registry is used; no new dependency and no new
  container. (These are the API process only, not host or worker CPU.)
- After recreating `sentinelai-api`, Grafana reloaded 8 panels.

    rate(process_cpu_seconds_total[1m])                    -> 0.004 (1 series)
    process_resident_memory_bytes / 1024 / 1024            -> 253.3 MB (1 series)
    rate(sentinelai_metrics_ingested_total{service!="unknown"}[5m]) -> 2 series, no unknown
    sum by (status) (sentinelai_incidents_total{severity!="unknown"}) -> open 2

- Grafana screenshot is Shagun's job.
