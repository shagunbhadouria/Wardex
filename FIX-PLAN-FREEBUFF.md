# Wardex — Fix Plan for Freebuff (Phase 7 fixes, then Phases 8–12)

**Owner / reviewer:** Shagun. **Implementer:** Freebuff. **Verifier:** Shagun runs every check on his own machine; Claude reviews diffs.

## 0. Read first, obey always

1. `Wardex-Blueprint-v2.md` — the locked contract (stack, tables, API, phases, exit criteria, Decision Log).
2. `industrial-vibe-coding-rules-v4.md` — the coding rules (R-xx, CR-xx).

Those two files are the rules. This file lists only **deltas and decisions**. Do not wait for a rule to be restated here; look it up there. If the two documents conflict with this file, **stop and ask** (R-67, R-68, CR-03). Never decide silently.

## 1. Working agreement (non-negotiable)

- **Push only. Never merge.** Never push to `main`. Never force-push. Never delete branches. Shagun merges, at the end, after review.
- **Branches:** `feature/phase-N-<slug>`, one per phase, stacked in order (each branch starts from the previous phase's last commit). Phase 7 fixes go on a **new** branch `feature/phase-7-fix` created from the current head of `feature/phase-7`. The existing `feature/phase-7` stays untouched as reference.
- **Commits:** small, one logical change each, `type(scope): description` under 72 chars, no source file over 300 lines (R-16). A commit Shagun cannot explain line by line is too big — split it (R-50).
- **Secrets:** never read, print, log, or commit `.env`. Never ask for real keys in chat. Real LLM keys live only in Shagun's local `.env`.
- **Evidence, not claims.** Do not write self-assessments ("Phase N complete", "all tests pass"). Delete `PHASE7_SUMMARY.md`. Instead write `docs/phase-N-evidence.md` containing only raw command output (see §5). Shagun re-runs everything himself.
- **No new dependencies without asking** (R-11). Removing dead ones is allowed where listed below.
- **Tests run in containers.** `make test` / `make lint` run on the host Python and are NOT the canonical check. Canonical test command (test image + Compose network):
  `docker build --target test -t wardex-test .` then
  `docker run --rm --network sentinelai-network -v "$PWD":/app -e DATABASE_URL=postgresql://postgres:postgres@postgres:5432/sentinelai -e REDIS_URL=redis://redis:6379/0 wardex-test pytest app/ --no-cov`
  Run `alembic upgrade head` in the API container first on a fresh database. Lint: `flake8 app`, `isort --check-only app`, `mypy app` inside the test image.

## 2. Hard stops — stop, write the question to `docs/decisions-pending.md`, and wait

- Anything that changes the locked stack, a table, an API contract, or a Blueprint phase scope.
- A rule or Blueprint exit criterion you cannot meet.
- Any test or check that fails and whose cause you do not fully understand.
- **Mandatory review stop: after Phase 7 fixes are pushed.** Do not start Phase 8 until Shagun says go. The Correlation Guard is the core of the project and must be reviewed before anything is built on top of it.

## 3. Decisions already made by Shagun (record them; do not relitigate)

| ID | Decision | Required follow-through |
|---|---|---|
| D1 | LLM provider is **NVIDIA's OpenAI-compatible API** through the existing provider-neutral `httpx` client (`LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL_FAST/SMART`), not Groq. Ollama stays the second fallback; the rule-based fallback stays the third. | Add Decision Log rows (Blueprint §7.2 format, CR-03 template) for: provider change Groq → NVIDIA-compatible; health key `llm` replacing `groq`; health key `api` present. Remove dead Groq pins (F3). Note in `CHANGELOG.md`. |
| D2 | `/health` services keys are `api, db, redis, celery, llm`. `llm` is `not_configured` / `healthy` / `unhealthy`. | Update the one failing health test (F2). Log in Decision Log (D1 row). |

## 4. Open decisions — do NOT build around these until Shagun answers

| ID | Question | Interim rule |
|---|---|---|
| D3 | The Blueprint's 12 phases contain no frontend or WebSocket phase, yet §2.4 defines WebSocket events and §1.2 lists a React dashboard. Where do they land? | Do not build any frontend. Keep `realtime/` and `shared/events.py` off the Phase 7 branch (F5). If Phase 7 logic depends on them, stop and report. |
| D4 | There is no `dev` branch although Blueprint §3.3 names one. | Use the stacked `feature/phase-N-*` branches above; do not create `dev` unless told. |

## 5. Phase 7 fix list (branch `feature/phase-7-fix`)

Baseline facts, verified by Shagun on his machine: `main` = 235 tests pass, flake8/isort/mypy clean. The Phase 7 draft (`7cd69d8`, 42 files, +4035/−68) = **4 failed, 231 passed — it added zero tests**.

**F1 — Rewrite 3 stale route tests** (`app/incident_analysis/test_routes.py`: `test_get_incident_returns_stub_detail`, `test_resolve_incident_returns_stub_response`, `test_resolve_incident_accepts_no_notes`). They assert the old stub's 200 for random UUIDs; the real routes correctly return 404 `NOT_FOUND`. Rewrite: create a real incident row for the 200 cases; add explicit 404 tests for unknown IDs; keep the auth/422 tests.

**F2 — Update `app/shared/test_health.py::test_get_service_health_returns_all_four_keys`** to the five keys in D2 (rename the test accordingly). Add tests for `check_llm()`: `not_configured` with the mock key, `healthy`/`unhealthy` with a fake probe, and the 60s cache.

**F3 — Dead dependency cleanup.** `groq`, `langchain-groq` (and `langchain` only if `grep` proves unused; `langgraph`/`langchain-core` stay) are no longer used by the client. Remove them from `requirements.txt` and `pyproject.toml` only after proving no import. Replace leftover "Groq" wording in `app/incident_analysis/models.py` and test strings with provider-neutral wording. Repo's own `.env.example` notes Groq retired `llama-3.1-70b-versatile`; make sure no code or doc still names it.

**F4 — Tests that do not exist yet (R-44, R-45, R-102).** Mock the LLM; the LLM is not under test, the system's reaction to its output is:
- **Correlation Guard** (`guard.py`): accepts an evidence-backed claim; rejects an uncorroborated claim; rejects a claim citing a non-existent metric/log; handles empty evidence; handles malformed/partial LLM output. Include a test that feeds **10 scripted LLM outputs** and asserts the Guard rejects at least one (Blueprint week-5 exit criterion). Log the measured rejection rate honestly; there is no target number.
- `evidence.py` / `evidence_builder.py`: window boundaries, missing data, deployment lookup (`list_between`).
- `graph.py` / `graph_state.py`: Coordinator → Analysis → Guard transitions, timeout, failure path → fallback.
- `llm_client.py`: retry/backoff, timeout, primary → Ollama → rule-based order, **one `llm_call_log` row per attempt including failures** (R-96), no secrets in logs.
- `rule_based.py`: fallback produces a diagnosis with the LLM fully down (R-95).
- `tasks.py` / `service.py`: Celery retry with exponential backoff, dead-letter handling (R-88), idempotency on redelivery.
- **R-66 mutation check:** for the Guard and the fallback order, deliberately break the code, show the new test fails, restore it. Paste both outputs into the evidence file.

**F5 — Scope separation.** Move out of the Phase 7 branch (park on their own branches, do not delete): `app/realtime/*` and `app/shared/events.py` (pending D3), `app/healing/repository.py` (Phase 8). For every remaining non-`incident_analysis` file the draft touched (`ingestion/tasks.py`, `ingestion/repository.py`, `deployment_risk/repository.py`, `shared/health.py`, `shared/llm_probe.py`, `config.py`, `main.py`, `docker-compose.yml`, `.github/workflows/ci.yml`, `Makefile`, `.env.example`, `scripts/smoke_incident_analysis.py`) write a one-line justification in the commit body. Unjustified change → revert it.

**F6 — Tech-debt markers (R-09).** `author_incident_rate` still returns 0.0 for everyone because nothing writes `Deployment.outcome` — add `TECH DEBT: <ID>` marker and register entry, resolved in Phase 8. Add the pending `TECH DEBT: ML-001` markers in `deployment_risk/repository.py` and `routes.py`. No silent debt.

**F7 — Hygiene found during verification:**
- Add `.gitattributes` (`* text=auto eol=lf`); the working tree is CRLF from Windows and every file shows as modified.
- Add `.dockerignore` (at minimum `.env`, `.git`, `.venv`, `__pycache__`, `*.joblib` if models should not be baked, `node_modules`). Currently `COPY . .` copies `.env` into images.
- Remove obsolete `version:` from `docker-compose.yml`; fix the 4 `FromAsCasing` Dockerfile warnings (`as` → `AS`).
- Add Makefile targets `test-docker` and `lint-docker` that run the canonical container commands from §1.
- Exclude test files from the coverage report in pytest config; the current "99%" counts the tests themselves. Report real source coverage; add Tech Debt entries for `shared/logging.py` (62%), `shared/middleware.py` (82%), `shared/seed.py` (0%).
- Fix `conftest.py` `SAWarning: transaction already deassociated from connection` or register it as debt.
- README: the structure tree is labelled `sentinelai/` but the repo root is `app/…`; "Key Features" describes unbuilt features in present tense — mark each Built / Planned (phase).

**Phase 7 exit evidence** (`docs/phase-7-evidence.md`, raw output only): full `pytest` summary with the new total; flake8 / isort / mypy exit codes; the R-66 mutation results; the 10-run Guard rejection output; a timed mocked-pipeline run against the 60s target; a **real** LLM smoke run (Shagun supplies the key locally) with secrets redacted. Then **STOP** (§2).

## 6. Phases 8–12 — after Shagun says go

Follow `Wardex-Blueprint-v2.md` §4.2 (phase scope) and §4.3 (exit criteria) exactly, and the rules file for everything else:

| Phase | Blueprint focus (do not widen) |
|---|---|
| 8 | Three-gate self-healing, Gate 3 = COUNT query on `remediations`; resolution logic that writes `Deployment.outcome` (unblocks Feature 6); postmortem generation. Start from the parked `healing/repository.py` only if it passes review. |
| 9 | Prometheus (6 custom metrics) + one Grafana dashboard in `docker-compose.monitoring.yml`. |
| 10 | Security hardening: OWASP checklist, secrets audit, invalid-token tests, `pip-audit`. |
| 11 | Load test (p95 < 200ms non-LLM) + 2 chaos scenarios (high error rate, memory leak). |
| 12 | README runnable by a stranger in under 10 minutes, demo script, docs. |

Per phase: own stacked branch → implement → Definition of Done (R-78) → `docs/phase-N-evidence.md` (raw output) → push, **do not merge** → next phase only if every exit criterion for the previous one is met with evidence. If any criterion fails, stop at that phase (R-77).

**Not Freebuff's job:** the Engineering Journal (R-76), the interview "honest failure story", and the v2 section of the demo narration (Blueprint §6) must be written by Shagun — he has to be able to defend them. Freebuff may draft neutral technical docs only.

## 7. Review protocol (Shagun + Claude)

Shagun re-runs the canonical commands on his machine. Claude reviews each branch diff against the Blueprint and rules and reports findings with confidence tags. Merge order at the end: Phase 7 fix → 8 → 9 → 10 → 11 → 12, each only after its evidence reproduces locally.
