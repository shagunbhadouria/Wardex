# OWASP Top 10 checklist (Phase 10, P10-2)

Each row names the file and test that evidence it, or states **not done**
with a Tech Debt ID. This file does not claim more than the code proves.

| Item | Status | Evidence | Gap / Tech Debt |
|---|---|---|---|
| **A01 Broken Access Control** | Done | `app/auth/dependencies.py` (`require_role` returns 403, never 404); `app/auth/test_dependencies.py`; every protected route rejects a missing or wrong credential (`app/auth/test_routes.py`, `app/shared/test_security_phase10.py`) | Per-service API keys are not stored yet; one shared `METRICS_API_KEY` hash. **TECH DEBT AUTH-002** (already recorded in `dependencies.py`). |
| **A02 Cryptographic Failures** | Done | RS256 JWTs (`app/auth/jwt_service.py`); bcrypt passwords (`passlib[bcrypt]`); API keys stored/compared as SHA-256; secrets only from env; HSTS + security headers (`app/shared/security_headers.py`, `test_security_headers.py`); secret scan in CI (`.secrets.baseline`) | 2 findings remain with no fixed release (`python-jose 3.5.0 PYSEC-2026-4298`, `ecdsa 0.19.2 PYSEC-2026-1325`), recorded in `security/pip-audit-baseline.txt`. **TECH DEBT SEC-001 (reduced from 45 to 2)**. |
| **A03 Injection** | Done | SQLAlchemy ORM queries throughout (no string-built SQL); Pydantic request schemas on every route; `test_invalid_body_returns_422_validation_envelope`; no shell execution anywhere | — |
| **A04 Insecure Design** | Done | Three-gate healing with label-scoped restart (Phase 8, `test_executor.py`, `test_gates.py`); rate limits per Blueprint 2.4 (`test_every_public_endpoint_has_its_blueprint_rate_limit`); `/health` now limited at 200/min as Blueprint lists | — |
| **A05 Security Misconfiguration** | Mostly done | Explicit CORS origins only (`app/main.py`; `test_cors_allows_only_configured_origins`); security headers (`test_security_headers.py`); error envelope never leaks traces (R-59; `test_invalid_tokens.py` checks no traceback/path) | Docker socket is mounted in the worker; documented in `README.md` (R-65) and limited to labelled containers. SEC-003 resolved: `grafana/provisioning/datasources/datasources.yml` is untracked (`git rm --cached`) and rendered from `.env` by `make monitoring`. Grafana admin defaults to `admin/admin` when `GRAFANA_ADMIN_PASSWORD` is unset — dev only. |
| **A06 Vulnerable and Outdated Components** | Done | `pip-audit` runs in CI via `scripts/pip_audit_gate.py` (fails on new findings); `.github/dependabot.yml` covers pip, GitHub Actions and Docker weekly; `detect-secrets` in CI. Pins upgraded: fastapi 0.168.1, pydantic 2.14.4, authlib 1.9.11, python-jose 3.5.0, langgraph 1.3.3, langchain-core 1.9.5 (pulls starlette 1.10.0, langsmith 0.17.0) | Audit went from 45 findings to 2, both with no fixed release: `python-jose 3.5.0 PYSEC-2026-4298` and `ecdsa 0.19.2 PYSEC-2026-1325` (transitive). **TECH DEBT SEC-001 (2, no fix yet)**. |
| **A07 Identification and Authentication Failures** | Done | `app/auth/test_invalid_tokens.py`: missing Bearer, expired (`TOKEN_EXPIRED`), bad signature, tampered payload, `alg=none`, wrong RSA key, HS256 public-key confusion, refresh reuse after rotation and after revoke — each 401 with contract code and no traceback. Refresh blacklist has TTL (`test_token_blacklist.py`). Auth endpoints rate limited (20/min, 30/min) | Blueprint 2.5 A07 asks for rate limiting on auth endpoints, 401 (not 500) on expired tokens, and Redis blacklist on logout — all done. Account lockout is not required: there is no password login, only Google OAuth, and the auth endpoints are rate limited. |
| **A08 Software and Data Integrity Failures** | Done | Docker base image pinned by tag AND digest (`python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34` in `Dockerfile`, all three stages); Prometheus/Grafana images pinned by version; GitHub webhook HMAC signature verification (`app/deployment_risk/security.py`, `test_security.py`, `test_routes.py` rejects a wrong secret); requirements pinned by `==`; no external scripts at runtime | Hash pinning of `requirements.txt` (`--require-hashes`) is not required by Blueprint A06/A08; recorded as optional hardening **TECH DEBT SEC-004**. |
| **A09 Security Logging and Monitoring Failures** | Done | structlog JSON logs with request id (`app/shared/middleware.py`); LLM key never logged (`app/incident_analysis/test_llm_client.py`); Prometheus metrics + Grafana dashboard with API health panels (Phase 9); `/health` probes db, redis, celery, llm | — |
| **A10 Server-Side Request Forgery** | Done | Outbound URLs come only from settings (`LLM_BASE_URL`, `OLLAMA_BASE_URL`); no route accepts a user-supplied URL; webhook payload is parsed as data and never fetched | — |

## Secrets audit (P10-5)

### History

`git log --all -- .env` shows `.env` was committed on the old `feature/phase-7-fix`
line and removed in commit `719e710` ("chore: remove .env from tracking; key must
be rotated"). The file is not tracked now and is in `.gitignore`.

**Rotation status: ROTATED — confirmed by Shagun (owner) on 2026-12-16.**
The agent did not read `.env` or the old secret. SEC-002 is closed.

### `# pragma: allowlist secret` (10 entries, all in tests, all dummy values)

| File:line | Value | Why it is not a secret |
|---|---|---|
| `app/deployment_risk/test_payload_parser.py:22` | `abc123def456` | fake commit SHA in a parser test |
| `app/deployment_risk/test_payload_parser.py:37` | `abc123def456` | same fake SHA assertion |
| `app/deployment_risk/test_routes.py:35` | `test_webhook_secret_12345` | test-only webhook secret constant |
| `app/deployment_risk/test_routes.py:70` | `abc123def456...` | fake commit SHA |
| `app/deployment_risk/test_routes.py:115` | `wrong_secret` | deliberately wrong HMAC secret |
| `app/incident_analysis/test_support.py:102` | `abc123def456` | fake commit SHA fixture |
| `app/incident_analysis/test_llm_client.py:40` | `real-key` | fake LLM key literal in a unit test |
| `app/incident_analysis/test_llm_client.py:41` | `https://example.com/v1` | example URL, not a credential |
| `app/incident_analysis/test_llm_client.py:85` | `real-key` | fake LLM key literal |
| `app/incident_analysis/test_llm_client.py:86` | `https://example.com/v1` | example URL |

### `.secrets.baseline` entries (10 files)

| File | Findings | Justification |
|---|---|---|
| `.env.example` | Basic Auth, Private Key, Slack Token | placeholder values that document required env vars |
| `.github/workflows/ci.yml` | Secret Keyword x4, Basic Auth x2, Private Key x1 | test-only DB/API keys and a throwaway test RSA keypair used only in CI |
| `app/config.py` | Secret Keyword, Basic Auth | default values in the settings class, overridden by env in real deployments |
| `migrations/versions/*.py` (6 files) | Hex High Entropy String | Alembic revision ID constants, not secrets |
