# Demo Prep — Phase 12

## Narrative (2 minutes)

**Problem:** Service receives anomalous metric snapshots → Isolation Forest flags spike → Correlation Guard rejects uncorroborated claim → Three-gate self-healing evaluates confidence + risk + history → If all gates pass, container restarts → Deployment risk scored → Incident resolved → Outcome written to deployment record → Prometheus metrics + Grafana dashboard show the full story.

**Key demo moments:**
1. **Anomaly detection** — POST /services/:id/metrics with elevated cpu/memory, watch Isolation Forest flag it (60s)
2. **Guard rejection** — same anomaly with insufficient corroboration, Guard rejects (30s)
3. **Self-healing pass** — after 3 successful gate evaluations, container restarts automatically (45s)
4. **Dashboard** — Grafana shows metrics ingested, anomalies, incidents, deployments by risk, LLM latency (20s)

## Edge cases covered

| Scenario | Input | Expected |
|---|---|---|
| Missing service name | POST /services/ without name | 422 VALIDATION_ERROR |
| Invalid JWT on /auth/google | bad token | 401 UNAUTHORIZED |
| Chaos: unknown scenario | POST /chaos/inject with "cpu-doom" | 422 |
| Low-confidence healing | confidence = 0.5 | Gate 1 fails → no auto-execute |
| High-risk action | database_restart | Gate 2 fails → no auto-execute |
| No prior history | fresh service, first incident | Gate 3 fails (0 successes) → no auto-execute |
| LLM unavailable | mock key only | Rule-based fallback produces diagnosis (R-95) |

## Run in under 10 minutes

From a clean checkout:

```bash
make dev          # starts api, worker, postgres, redis
make smoke-incident  # runs a real LLM key against the API (Phase 7)
make test         # runs the full pytest suite (269+ tests)
make monitoring   # starts Prometheus + Grafana (Phase 9)
open http://localhost:3002  # view dashboard
open http://localhost:8000/docs  # view API contract
```

All CI checks pass on `feature/phase-12-demo-prep`. The README has a `(Built, Phase 12)` badge — a stranger can run the stack and see the demo story in < 10 minutes.

## Backup plan

If the real LLM key is unavailable (no NVIDIA key rotated), the system degrades gracefully:

- Rule-based fallback in `app/incident_analysis/rule_based.py` produces a diagnosis
- LLM calls are logged with latency and cost estimate (R-96)
- Health endpoints return `degraded` not `healthy` when LLM is mock-only (R-89)
- All 269+ unit tests pass without a real LLM key
