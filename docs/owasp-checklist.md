# OWASP Top 10 checklist (Phase 10, P10-2)

Each row names the file and test that evidence it, or states **not done**
with a Tech Debt ID. This file does not claim more than the code proves.

| Item | Status | Evidence | Gap / Tech Debt |
|---|---|---|---|
| **A01 Broken Access Control** | Done | `app/auth/dependencies.py` (`require_role` returns 403, never 404); `app/auth/test_dependencies.py`; every protected route rejects a missing or wrong credential (`app/auth/test_routes.py`, `app/shared/test_security_phase10.py`) | Per-service API keys are not stored yet; one shared `METRICS_API_KEY` hash. **TECH DEBT AUTH-002** (already recorded in `dependencies.py`). |
| **A02 Cryptographic Failures** | Mostly done | RS256 JWTs (`app/auth/jwt_service.py`); bcrypt passwords (`passlib[bcrypt]`); API keys stored/compared as SHA-256; secrets only from env; HSTS + security headers (`app/shared/security_headers.py`, `test_security_headers.py`); secret scan in CI (`.secrets.baseline`) | Pinned dependencies carry known CVEs. A gate now fails CI on any NEW finding (`scripts/pip_audit_gate.py`, `security/pip-audit-baseline.txt`). Upgrading the 45 known findings needs approval (R-11). **TECH DEBT SEC-001**. |
| **A03 Injection** | Done | SQLAlchemy ORM queries throughout (no string-built SQL); Pydantic request schemas on every route; `test_invalid_body_returns_422_validation_envelope`; no shell execution anywhere | — |
| **A04 Insecure Design** | Done | Three-gate healing with label-scoped restart (Phase 8, `test_executor.py`, `test_gates.py`); rate limits per Blueprint 2.4 (`test_every_public_endpoint_has_its_blueprint_rate_limit`); `/health` now limited at 200/min as Blueprint lists | — |
| **A05 Security Misconfiguration** | Mostly done | Explicit CORS origins only (`app/main.py`; `test_cors_allows_only_configured_origins`); security headers (`test_security_headers.py`); error envelope never leaks traces (R-59; `test_invalid_tokens.py` checks no traceback/path) | Docker socket is mounted in the worker; documented in `README.md` (R-65) and limited to labelled containers. `grafana/provisioning/datasources/datasources.yml` is still tracked with the dev default `postgres/postgres` although the render script calls it gitignored. **TECH DEBT SEC-003**. Grafana admin defaults to `admin/admin` when `GRAFANA_ADMIN_PASSWORD` is unset — dev only. |
| **A06 Vulnerable and Outdated Components** | Partial | `pip-audit` runs in CI via `scripts/pip_audit_gate.py` (fails on new findings); `.github/dependabot.yml` covers pip, GitHub Actions and Docker weekly; `detect-secrets` in CI | 45 findings at baseline in `security/pip-audit-baseline.txt` (authlib, python-jose, starlette, langgraph, langchain-core, langsmith, orjson, ecdsa). Four have no fixed release yet. **TECH DEBT SEC-001**. |
| **A07 Identification and Authentication Failures** | Done | `app/auth/test_invalid_tokens.py`: missing Bearer, expired (`TOKEN_EXPIRED`), bad signature, tampered payload, `alg=none`, wrong RSA key, HS256 public-key confusion, refresh reuse after rotation and after revoke — each 401 with contract code and no traceback. Refresh blacklist has TTL (`test_token_blacklist.py`). Auth endpoints rate limited (20/min, 30/min) | No account lockout / login attempt counter (login happens only through Google OAuth). **TECH DEBT AUTH-003** (accepted for this scope). |
| **A08 Software and Data Integrity Failures** | Done | GitHub webhook HMAC signature verification (`app/deployment_risk/security.py`, `test_security.py`, `test_routes.py` rejects a wrong secret); requirements are version-pinned; shared event bus used for state changes | Requirements are pinned with `==` but without hash pinning (`--require-hashes`). **TECH DEBT SEC-004**. |
| **A09 Security Logging and Monitoring Failures** | Done | structlog JSON logs with request id (`app/shared/middleware.py`); LLM key never logged (`app/incident_analysis/test_llm_client.py`); Prometheus metrics + Grafana dashboard with API health panels (Phase 9); `/health` probes db, redis, celery, llm | — |
| **A10 Server-Side Request Forgery** | Done | Outbound URLs come only from settings (`LLM_BASE_URL`, `OLLAMA_BASE_URL`); no route accepts a user-supplied URL; webhook payload is parsed as data and never fetched | — |

## Secrets audit (P10-5)

### History

`git log --all -- .env` shows `.env` was committed on the old `feature/phase-7-fix`
line and removed in commit `719e710` ("chore: remove .env from tracking; key must
be rotated"). The file is not tracked now and is in `.gitignore`.

**Rotation status: NOT VERIFIED BY AGENT.** The agent must not read `.env` or the
old secret, so it cannot confirm the exposed key was rotated. Shagun must confirm
the key from that history is revoked and replaced. **TECH DEBT SEC-002**.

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
| `grafana/provisioning/datasources/datasources.yml` | Secret Keyword | local dev defaults `postgres/postgres`; see **TECH DEBT SEC-003** above |
| `migrations/versions/*.py` (6 files) | Hex High Entropy String | Alembic revision ID constants, not secrets |
