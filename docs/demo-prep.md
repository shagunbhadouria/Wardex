# Demo Preparation Runbook (Phase 12)

Technical run book only. The demo narrative, the "honest failure story",
the v2 section, and the Engineering Journal are written by the project
owner (R-76, R-50). This document supplies the technical steps.

## Architecture overview

SentinelAI is a modular monolith:

- FastAPI API server (async HTTP + WebSocket)
- Celery 5 worker on Redis
- PostgreSQL 15 (six tables: services, metric_snapshots, deployments,
  incidents, remediations, llm_call_log)
- Prometheus + Grafana (optional, `make monitoring`)

Flow: external event -> FastAPI validates and acknowledges (<50 ms) ->
Celery task -> Isolation Forest scores the metric, or XGBoost scores the
deployment -> on confirmed anomaly, the 3-node LangGraph pipeline
(Coordinator -> Analysis -> Correlation Guard) runs -> three self-healing
gates are evaluated -> result is broadcast over WebSocket and stored.

## Pre-demo checklist

1. Train models once: `make train-models-docker`.
2. Start core services: `make dev`.
3. Seed demo data: `make seed`.
4. Start monitoring (optional): `make monitoring`.
5. Verify health: `curl http://localhost:8000/health`.

## Demo storyline (about 7 minutes, Blueprint 6.1)

1. Problem (20s): manual log archaeology and risky deploys.
2. Architecture overview (40s): modular monolith, four services, two ML
   models, three-gate healing.
3. Live anomaly detection (90s): post a metric spike, watch
   `anomaly_detected` on the dashboard.
4. Live incident analysis with the Correlation Guard (90s): show a claim
   being rejected.
5. Self-healing gates (45s): show Gate 1/2/3 pass or fail.
6. Deployment risk demo (45s): send a GitHub webhook, show the risk score.
7. Honest failure story (60s): owner's own words.
8. What you would add in v2 (30s): owner's own words.

## Deployment-risk segment

Send a GitHub push webhook to
`/api/v1/deployments/webhook?service_id=<service_uuid>` with the
`GITHUB_WEBHOOK_SECRET`. The API returns 202 with `risk_score: null`;
the worker scores the deployment with XGBoost and stores the score and
the top-3 global model importance features, each with this deployment's
feature value. Show the score and the chart labelled as global model
importance.

## Self-healing gate explanation

Gate 1: confidence score above `CONFIDENCE_GATE_THRESHOLD` (0.82).
Gate 2: action risk class is LOW or MED, never HIGH.
Gate 3: at least `MIN_HEALING_SUCCESSES` (3) verified successful
remediations for the same service, anomaly type, and action, counted
from the `remediations` table (`success = true`).

`make seed` writes three labelled synthetic successes for
`demo-payment-api` so Gate 3 can be demonstrated. Every seeded row
carries the `[SYNTHETIC DEMO DATA]` marker in the incident root cause.

Gate 3 counts successes by service, anomaly type, and action. The seed
writes `cpu_spike` + `container_restart` successes for
`demo-payment-api`. A chaos run used the same service; only the anomaly
type differed (`mixed` instead of `cpu_spike`), so Gate 3 blocked that
incident. The seed is not changed to force a pass.

## Clean demo database (keeps current data)

Do not delete rows or volumes from the development database. Create a
separate database in the same PostgreSQL container and point the same
API/worker containers at it with a compose override. Inside the container
the database host is `postgres`, not `localhost`. The base compose file
hardcodes `DATABASE_URL`, so an environment prefix on the host is ignored;
pass it with `-e` for one-off commands, or use the override file for the
running API and worker.

```bash
# 1. One-time: create a fresh database (does not touch sentinelai)
docker exec sentinelai-postgres createdb -U postgres wardex_demo
# 2. Create the schema in the demo database
docker compose run --rm --no-deps \
  -e DATABASE_URL=postgresql://postgres:postgres@postgres:5432/wardex_demo \
  sentinelai-api alembic upgrade head
# 3. Seed ONLY the labelled synthetic demo history (`[SYNTHETIC DEMO DATA]`)
docker compose run --rm --no-deps \
  -e DATABASE_URL=postgresql://postgres:postgres@postgres:5432/wardex_demo \
  sentinelai-api python -m app.shared.seed
# 4. Point the same API/worker containers at the demo database
#    (same ports and container names; only DATABASE_URL changes):
docker compose -f docker-compose.yml -f docker-compose.demo.yml up -d
```

The demo database contains no test services or leftover incidents, and the
current `sentinelai` database stays untouched. To switch back to the normal
database, run:

```bash
docker compose up -d
```

To throw the demo away, drop only `wardex_demo`; the main database is
unchanged.

## Backup plan

- If the LLM provider is down, the rule-based fallback
  (`app/incident_analysis/rule_based.py`) still produces a diagnosis.
- If the Celery worker is down, `/health` reports `celery: unhealthy`.
- If models are missing, the worker logs `worker.models_missing` and
  skips scoring; run `make train-models-docker`.

## Honest limits to state in the demo

- Gate 3 is a static success counter, not reinforcement learning.
- Episodic retrieval uses a SQL filter on the incident fingerprint, not
  vector search; the corpus size does not justify an ANN index.
- The chaos scenarios drive synthetic metric snapshots through the real
  ingestion path; they are not live traffic.