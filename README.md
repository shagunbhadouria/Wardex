# SentinelAI

> **Autonomous Operational Intelligence & Observability Platform**
>
> *Detect infrastructure anomalies, predict deployment risks before shipping, and run deterministically validated LLM root cause analysis with 3-gate self-healing.*

---

## 🌟 Key Features

- **Real-Time Metric Anomaly Detection** (Built, Phase 6): Unsupervised point anomaly detection using **Isolation Forest** with adaptive baselines refitted on real metrics.
- **Pre-Deployment Risk Scoring** (Built, Phase 6): Real-time 0–100 risk scoring with **XGBoost** on 6 high-signal deployment features via GitHub webhooks (< 800ms).
- **Deterministic Correlation Guard** (Built, Phase 7): Safety engine that validates every LLM causal claim against actual metric and log evidence before surfacing it to humans.
- **3-Node LangGraph Incident Pipeline** (Built, Phase 7): Focused state graph (Coordinator $\rightarrow$ Analysis Agent $\rightarrow$ Correlation Guard) delivering validated RCA in < 60s.
- **3-Gate Self-Healing Safety System** (Built, Phase 8): Autonomous actions bounded by Confidence ($>0.82$), Risk Class (`LOW`/`MED`, never `HIGH`), and Historical Success Count ($\ge 3$).
- **Integrated Observability** (Built, Phase 9): Prometheus metrics (`/metrics`) + Grafana dashboard for service health and LLM call latency tracking.
- **Security Hardening** (Built, Phase 10): OWASP A01–A10 checklist, pip-audit gate, invalid-token tests, rate limits, CORS, and input validation.
- **Performance and Chaos** (Built, Phase 11): p95 < 200 ms for non-LLM endpoints, two chaos scenarios that run end to end.
- **Docs and Demo Prep** (Built, Phase 12): technical runbook, seed data, and container-based test/lint commands.

---

## 🏗️ Architecture

SentinelAI is built as a **Modular Monolith** with an asynchronous background worker layer:
- **API Server**: FastAPI (async HTTP & WebSocket endpoints, < 50ms ack)
- **Task Worker**: Celery 5 consuming from Redis
- **Primary Datastore**: PostgreSQL 15
- **Broker & Cache**: Redis 7
- **Observability Stack**: Prometheus (6 custom metrics) + Grafana

---

## 🚀 Quickstart (Under 10 Minutes)

### 1. Prerequisites
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (Docker + Docker Compose)
- Git
- Python 3.11+ (for local development)
- LLM API Key (NVIDIA OpenAI-compatible API by default; only needed from Phase 7, incident analysis)

### 2. Clone & Configure Environment
```bash
git clone https://github.com/shagunbhadouria/Wardex.git
cd Wardex

cp .env.example .env
# Edit .env: set METRICS_API_KEY and GITHUB_WEBHOOK_SECRET, and
# JWT_PRIVATE_KEY / JWT_PUBLIC_KEY. LLM_API_KEY is only needed from Phase 7.
```

### 3. Train the Models (once)
The Isolation Forest and XGBoost artifacts are not committed (`models/*` is
gitignored). `docker-compose` bind-mounts the repo over `/app`, which hides
anything baked into the image, so train into the mounted `./models` folder:
```bash
make train-models-docker   # or `make train-models` with a local Python env
```
If the worker starts without them it logs a `worker.models_missing` error and
scoring is skipped.

### 4. Start the Core Services
```bash
make dev
# Starts: FastAPI Backend, Celery Worker, PostgreSQL 15, Redis 7
```
Core services will be available:
- **FastAPI Backend**: `http://localhost:8000`
- **Interactive OpenAPI Docs**: `http://localhost:8000/docs`
- **PostgreSQL**: `localhost:5432`
- **Redis**: `localhost:6379`

### After a merge (migrations and worker restart)

The API container runs `alembic upgrade head` on startup, so a merge that
adds a migration no longer leaves `/api/v1/incidents` returning 500 until
the migration is run by hand. The worker has no auto-reload; it keeps
running the old Python code until it is restarted. After pulling a merge:

```bash
# Rebuild if Dockerfile or dependencies changed, then start/update containers
docker compose up -d --build
# Load the new worker code (the bind mount is live, the process is not)
docker compose restart sentinelai-worker
# Confirm the schema is at head and the API is healthy
docker compose exec sentinelai-api alembic current
curl http://localhost:8000/health
```

Manual migration (only needed if the API did not start):
```bash
docker compose exec sentinelai-api alembic upgrade head
```

> **Security note (self-healing, R-65):** the Celery worker mounts
> `/var/run/docker.sock`. That socket gives root-equivalent access to this
> Docker host, so run the worker only on a machine you control. Wardex
> restarts a container only when it carries both labels
> `wardex.restartable=true` and `wardex.service=<service name>`, and never
> builds a container name from a submitted service name. The database and
> Redis containers carry no such label, so they can never be a target.

### 5. Optional: Start Monitoring Stack
```bash
make monitoring
# Starts: Prometheus (localhost:9090) and Grafana (localhost:3002)
```

### 6. Health Check
Verify system status:
```bash
curl http://localhost:8000/health
# Returns: {"success":true,"data":{"status":"healthy","services":{"api":"healthy","db":"healthy","redis":"healthy","celery":"healthy"}},...}
```

---

## 🔌 Sending Data

**Metrics** (service agents, API key auth):
```bash
curl -X POST http://localhost:8000/api/v1/services/<service_id>/metrics \
  -H "X-API-Key: $METRICS_API_KEY" -H "Content-Type: application/json" \
  -d '{"cpu_percent":35,"memory_percent":45,"error_rate":0.5,"api_latency_ms":120,"request_count":500}'
```
The worker scores the snapshot asynchronously; `is_anomalous` and
`anomaly_score` are stored on the row.

**GitHub deployments**: in the repo's webhook settings set the Payload URL to
`https://<host>/api/v1/deployments/webhook?service_id=<service_uuid>`, content
type `application/json`, and a secret equal to `GITHUB_WEBHOOK_SECRET`, event
`push`. The 202 response has `risk_score: null`; the score is computed by the
worker and stored on the deployment (see `OBS-003` in `CHANGELOG.md`).

---

## 🧪 Testing & Linting

```bash
# Run unit & integration tests with coverage (414 tests)
make test

# Run code style & type checks (flake8, isort, mypy)
make lint

# Auto-format codebase
make format
```

## 🎬 Demo notes

- Use a fresh service for chaos demos; do not reuse a service that already
  has incidents or remediations.
- Do not run `pytest` before a demo: it writes to the live database and
  Prometheus counters.
- Clean demo without deleting current data: see
  `docs/demo-prep.md` → "Clean demo database".
- Offline Correlation Guard rejection demo (synthetic evidence, clearly
  labelled, does not touch the live pipeline): `make guard-demo`.

---

## 📁 Repository Structure

> **Build status:** Phases 1–12 implemented (foundation, backend skeleton,
> database layer, auth & security, ingestion pipeline, ML models, incident
> analysis, self-healing, observability, security hardening, performance
> and chaos, docs and demo prep). See `CHANGELOG.md` for per-phase detail.
> Isolation Forest and XGBoost are trained on synthetic data (held-out:
> 0% false positives, 100% injected-anomaly catch rate, 84.25% deployment
> risk accuracy). These are bootstrap figures, not real-world performance.
> Incident routes, healing, Prometheus metrics and the `/ws/dashboard`
> WebSocket are wired. See `CHANGELOG.md` for the phase roadmap,
> per-phase detail and the technical-debt register, and
> `Wardex-Blueprint-v2.md` Section 4.2 for the full phase order.

```
./
├── app/
│   ├── main.py                     # FastAPI application factory, 13 routes, auth + rate limiting wired
│   ├── config.py                   # Pydantic settings & env validation (fail-fast in production)
│   ├── database.py                 # SQLAlchemy 2.0 engine & session
│   ├── celery_app.py               # Celery app instance — 2 task modules registered (ingestion, deployment_risk)
│   ├── shared/                     # Constants, errors, logging, middleware, types, rate_limit, redis_client, health, celery_retry, model_check
│   ├── auth/                       # Google OAuth, RS256 JWT, RBAC, API keys — real, Phase 4
│   ├── services/                   # Service CRUD — real DB reads/writes, JWT-gated
│   ├── ingestion/                  # Metric snapshots — real DB reads/writes + async Isolation Forest scoring (Phase 5/6)
│   ├── anomaly_detection/          # Isolation Forest model class + synthetic training data (Phase 6, real)
│   ├── deployment_risk/            # GitHub webhook (HMAC) -> DeploymentService -> async XGBoost scoring (Phase 6, real)
│   ├── ml/                         # Flat-JSON training run logger — the MLflow replacement (Phase 6, real)
│   ├── incident_analysis/          # LangGraph 3-node pipeline + Correlation Guard (Phase 7)
│   ├── healing/                    # Three-gate self-healing, Gate 3 reads remediations COUNT (Phase 8)
│   ├── chaos/                      # Two chaos scenarios: high-error-rate and memory-leak (Phase 11)
│   └── test_main.py                # Health check tests (co-located per R-17)
├── migrations/                     # 9 Alembic migrations: 6 Blueprint tables + users + incident claims
├── scripts/                        # train_isolation_forest.py, train_xgboost.py — offline model training (Phase 6)
├── models/                         # Trained model artifacts (.joblib, gitignored); run `make train-models-docker`
├── prometheus/                     # Prometheus scrape config & alert rules (used from Phase 9)
├── grafana/                        # Grafana datasources & dashboards (used from Phase 9)
├── docker-compose.yml              # 4 Core services (api, worker, db, redis)
├── docker-compose.monitoring.yml   # Prometheus & Grafana stack (opt-in, see make monitoring)
├── Dockerfile                      # Multi-stage container build (prod image excludes dev/test deps)
├── Makefile                        # Developer workflows
├── CHANGELOG.md                    # Per-phase summary — what was built, decisions made, tech debt
└── pyproject.toml                  # Project metadata & tool config
```

---

## 📜 Governance & Rules
This project follows [**Industrial Vibe Coding Rules v4**](industrial-vibe-coding-rules-v4.md) and the [**SentinelAI Master Blueprint v2**](Wardex-Blueprint-v2.md).
