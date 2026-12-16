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

    TECH DEBT SEC-001  upgrade 45 vulnerable pins (needs approval, R-11)
    TECH DEBT SEC-002  owner must confirm the old .env credential was rotated
    TECH DEBT SEC-003  untrack grafana/provisioning/datasources/datasources.yml
    TECH DEBT SEC-004  hash-pinned requirements
    TECH DEBT AUTH-002 per-service API keys (existing)
    TECH DEBT AUTH-003 no account lockout (Google-only login)
