# Phase 7 — why files outside `app/incident_analysis/` changed

FIX-PLAN §5 F5 asks for one justification line per non-module file this
branch touches. The justifications live here instead of in each commit
body because the commits were already pushed and rewriting them would
need a force-push, which §1 forbids.

Files under `app/incident_analysis/` need no entry. Everything else:

| File | Why |
|---|---|
| `app/main.py` | Registers the incident routes; adds the `llm` key to `/health` wiring. |
| `app/config.py` | The LLM settings became provider-neutral (`LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL_FAST/SMART`) plus incident thresholds — config, not hardcoded (R-34, R-38). |
| `app/celery_app.py` | Adds `app.incident_analysis.tasks` to `include`. Without it the worker never sees the task. |
| `app/shared/health.py` | `check_llm()` and the fifth `/health` key (D2). |
| `app/shared/llm_probe.py` | New: one probe used by `/health` and the smoke script, so the "is the provider reachable" answer is defined once. |
| `app/shared/constants.py` | Provider-neutral model/`LLM_MOCK_API_KEY` constants; the old `GROQ_MODEL_*` names duplicated `app.config`. |
| `app/shared/errors.py` | One error code for "analysis failed / timed out" so routes return the same envelope as the rest of the API. |
| `app/ingestion/repository.py` | `list_between()` — the evidence window query the builder needs; no other module could supply it. |
| `app/ingestion/tasks.py` | Confirms an incident after N anomalies in a window, then dispatches analysis. |
| `app/deployment_risk/repository.py` | `list_between()` for deployment evidence; `TECH DEBT: ML-003` marker on `author_incident_rate`. |
| `app/deployment_risk/routes.py` | `TECH DEBT: ML-001` marker only; no behaviour change. |
| `app/deployment_risk/tasks.py` | Publishes `deployment_scored`, the retrieval path for tech debt OBS-003. |
| `app/healing/repository.py` | Phase 8 code, parked here because `incident_analysis/service.py` imports it for the Gate 3 COUNT. Pending D3/Phase 8 review. |
| `app/realtime/routes.py`, `app/shared/events.py` | Pending D3; imported by `main.py` and three task modules, so they cannot be removed without breaking the pipeline. See `docs/decisions-pending.md`. |
| `app/shared/test_health.py` | F2: five-key test plus `check_llm()` cases. |
| `conftest.py` | One fixture so guard/LLM tests can control clocks and env without touching global state. |
| `requirements.txt`, `pyproject.toml` | F3: dead `groq`/`langchain-groq`/unused `langchain` removed; coverage omits test files; mypy override entries for new files. |
| `.env.example` | Provider-neutral LLM block, Ollama fallback, incident and guard thresholds. |
| `.github/workflows/ci.yml` | `feature/phase-7-fix` added to triggers; `GROQ_API_KEY` replaced by the mock `LLM_API_KEY`. |
| `docker-compose.yml` | `LLM_*` env passed to api and worker; obsolete `version:` key removed. |
| `Makefile` | `smoke-incident`, `test-docker`, `lint-docker` (the canonical container commands from §1). |
| `Dockerfile` | F7: `as` → `AS` (4 build warnings). |
| `.gitattributes`, `.dockerignore` | F7: LF normalisation; stop `COPY . .` from baking `.env` into images. |
| `.secrets.baseline` | Re-normalised after the placeholder-secret false positives; no real secret added. |
| `scripts/smoke_incident_analysis.py` | `make smoke-incident` — the real-LLM smoke run the exit evidence needs. |
| `README.md` | F7: repo root label; features marked Built/Planned. |
| `CHANGELOG.md`, `Wardex-Blueprint-v2.md` | D1/D2 records. |
| `docs/decisions-pending.md`, `docs/phase-7-evidence.md` | The plan's required outputs. |
| `FIX-PLAN-FREEBUFF.md` | The fix plan itself, committed at your request. |
