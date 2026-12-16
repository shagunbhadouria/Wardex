# Phase 10 evidence (raw output only)

Branch `feature/phase-10-prep` (stacked on `main` after Phase 9, PR #6).

## Container checks

    flake8=0
    isort=0
    Success: no issues found in 148 source files
    351 passed, 12 warnings in 59.38s

New test files in this phase:

    app/auth/test_invalid_tokens.py         (9 tests)
    app/shared/test_security_phase10.py     (4 tests)

## P10-1 — pip-audit in CI + Dependabot

CI step added to Stage 1: `python scripts/pip_audit_gate.py`.
`.github/dependabot.yml` added for pip, github-actions and docker (weekly).

Gate output in the test container:

    $ python scripts/pip_audit_gate.py
    pip-audit: 45 known findings (baseline 45)
    gate=0

The 45 findings are recorded in `security/pip-audit-baseline.txt`
(TECH DEBT SEC-001: pinned upgrades need approval under R-11). The gate fails
CI on any finding that is not in that file. First audit, before the baseline:

    authlib        1.3.1   ... fix 1.9.1
    python-jose    3.3.0   PYSEC-2024-232/233 fix 3.4.0; PYSEC-2025-185, PYSEC-2026-4298 no fix
    langgraph      0.1.9   ...
    langchain-core 0.2.43  ...
    langsmith      0.1.147 ...
    orjson         3.13.0  no fix
    starlette      0.37.2  fix 0.40.0 / 0.47.2 / 1.x
    ecdsa          0.19.2  no fix

## P10-3 — invalid-token tests

All in `app/auth/test_invalid_tokens.py`; each asserts 401, the contract error
code, and no `Traceback` / `File "` / `/app/` in the response body:

    test_missing_bearer_header_returns_unauthorized        -> UNAUTHORIZED
    test_expired_access_token_returns_token_expired         -> TOKEN_EXPIRED
    test_bad_signature_returns_token_invalid                -> TOKEN_INVALID
    test_tampered_payload_returns_token_invalid             -> TOKEN_INVALID
    test_alg_none_token_returns_token_invalid               -> TOKEN_INVALID
    test_token_signed_with_wrong_key_returns_token_invalid  -> TOKEN_INVALID
    test_hs256_signed_with_public_key_returns_token_invalid -> TOKEN_INVALID
    test_refresh_token_reuse_after_rotation_returns_401     -> TOKEN_EXPIRED
    test_refresh_token_reuse_after_revoke_returns_401       -> TOKEN_EXPIRED

## P10-4 — rate limits, CORS, input validation

`GET /health` had no limit although Blueprint 2.4 lists 200/min; added
`@limiter.limit("200/minute")` in `app/main.py`.

`test_every_public_endpoint_has_its_blueprint_rate_limit` checks all 13
blueprint endpoints are registered in `limiter._route_limits` with the listed
number. `test_third_request_over_limit_gets_429_envelope` checks 429 with code
`RATE_LIMIT_EXCEEDED`. `test_cors_allows_only_configured_origins` checks the
allowed origin is echoed and `http://evil.example` gets no header.
`test_invalid_body_returns_422_validation_envelope` checks 422 +
`VALIDATION_ERROR`.

Live check before the /health change (curl against the running API, 21 POSTs to
the 20/min endpoint):

    status=429
    {"success":false,"data":null,"error":{"code":"RATE_LIMIT_EXCEEDED","message":"20 per 1 minute","fields":null},"meta":{"version":"v1","request_id":"d624d5ef-9d6f-4c26-aaf3-4e001f1a40a4","timestamp":"2026-12-16T05:57:25.297748Z"}}

## P10-5 — secrets audit

See `docs/owasp-checklist.md` section "Secrets audit": `.env` history commit
`719e710`, 10 `pragma: allowlist secret` entries (all dummy test values),
10 `.secrets.baseline` files justified.

Open items recorded there:

    TECH DEBT SEC-001  reduced to 2 findings with no fixed release
    TECH DEBT SEC-002  closed: owner confirmed the old .env key was rotated (2026-12-16)
    TECH DEBT SEC-003  closed: datasources.yml untracked (git rm --cached)
    TECH DEBT SEC-004  hash-pinned requirements (optional; not required by Blueprint)
    TECH DEBT AUTH-002 per-service API keys (existing)

A07: account lockout is not required by Blueprint 2.5 (no password login) —
noted in the checklist instead of a Tech Debt ID.
A08: Dockerfile bases now pin the digest
`python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34`
in all three stages.

## Follow-up fixes after review of the checklist

### SEC-001 — vulnerable pins upgraded (owner approved)

    fastapi          0.111.0 -> 0.168.1   (pulls starlette 1.10.0)
    pydantic         2.7.4   -> 2.14.4
    authlib          1.3.1   -> 1.9.11
    python-jose      3.3.0   -> 3.5.0
    langgraph        0.1.9   -> 1.3.3
    langchain-core   0.2.43  -> 1.9.5      (pulls langsmith 0.17.0)

`pip check`: `No broken requirements found.`
`pip-audit -r requirements.txt`: 45 findings -> 2 findings, both with no
fixed release (`python-jose 3.5.0 PYSEC-2026-4298`, `ecdsa 0.19.2
PYSEC-2026-1325`). Baseline updated to those two.

### SEC-003 — untracked local-rendered datasource file

    git rm --cached grafana/provisioning/datasources/datasources.yml

`.gitignore` already listed the file; `make monitoring` renders it from
`.env`. The `.secrets.baseline` entry for it was removed (10 -> 9 files).

### SEC-002 — closed

Owner (Shagun) confirmed on 2026-12-16 that the key exposed in the old
`feature/phase-7-fix` `.env` history was rotated. Agent did not read `.env`.

### Checks after these fixes (test image rebuilt)

    $ python scripts/pip_audit_gate.py
    pip-audit: 2 known findings (baseline 2)
    gate=0
    flake8=0
    isort=0
    Success: no issues found in 148 source files
    351 passed, 10 warnings in 56.42s
