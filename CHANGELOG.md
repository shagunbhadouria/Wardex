# Changelog

All notable changes to SentinelAI, organized by Blueprint v2 phase
(`Wardex-Blueprint-v2.md` Section 4.2). Each entry follows the
end-of-session format mandated by Rule R-02
(`industrial-vibe-coding-rules-v4.md`): what was built, decisions made,
current phase status, open blockers, and any Blueprint deviations.

---

## Phase 4 — Auth & Security

**WHAT WAS BUILT:**
- `users` table (migration `e134ab60746e`) — reconstructed from a real
  spec gap: Blueprint v2 Section 2.3's locked six-table list never
  included a `users` table despite Section 2.5 requiring one. Columns
  (`google_sub`, `email`, `name`, `role`, `is_active`, timestamps)
  documented and justified in `app/auth/models.py`'s docstring.
- RS256 JWT issuance/verification (`app/auth/jwt_service.py`) — 15min
  access tokens, 7-day refresh tokens, `jti`-based claims for
  individual blacklisting.
- Redis-backed refresh token blacklist (`app/auth/token_blacklist.py`)
  — supports rotation (old token blacklisted on every refresh) and
  explicit revoke (the `revoke` flag on `POST /auth/refresh`, folding
  logout into refresh per Blueprint v2 Section 2.4's WHY note).
- Google OAuth code exchange (`app/auth/google_oauth.py`) — built
  against Authlib's `AsyncOAuth2Client`. **Never tested against real
  Google endpoints** — this sandbox/dev environment's network egress
  does not reach `accounts.google.com` or `www.googleapis.com`
  (confirmed via a live request returning `host_not_allowed`). Covered
  by unit tests mocking the httpx/Authlib boundary instead.
- `AuthService` (`app/auth/service.py`) — orchestrates Google exchange
  → create/update user → issue token pair. First-ever registered user
  is automatically promoted to `admin` (the automated equivalent of
  Blueprint v2 Section 2.5's "First registered user, manually
  promoted"); every user after that defaults to `engineer`.
- RBAC dependencies (`app/auth/dependencies.py`) — `get_current_user`
  (JWT), `require_role(*roles)` (403 not 404 on mismatch, per OWASP
  A01), `require_api_key` (SHA-256 comparison, fails closed if
  unconfigured).
- Redis-backed rate limiting (`app/shared/rate_limit.py`, via
  `slowapi`) — applied to every endpoint per the locked contract's
  per-endpoint limits (20/min, 30/min, 100/min, 1000/min, 5/min).
  Confirmed live: exactly 5 requests succeed on a 5/min-limited route
  before the 6th returns 429.
- Auth actually wired onto all 13 route handlers — `GET/POST
  /services`, `GET/POST /services/:id/metrics`, `GET /deployments`,
  `GET /incidents`, `GET /incidents/:id`, `POST
  /incidents/:id/resolve`, `POST /chaos/inject` (admin-only).
  `POST /deployments/webhook` intentionally left unauthenticated —
  its contract mechanism is GitHub HMAC, which is real Phase 6 work,
  not something to approximate with JWT/API-key as a stopgap.

**DECISIONS MADE:**
- `users` table reconstructed rather than left unbuilt — Reason: the
  auth flow in Section 2.5 cannot function without it — Tradeoff:
  schema not explicitly locked by the Blueprint, so documented
  reasoning stands in for a missing spec (same pattern already used
  for `incidents`' column list).
- Shared single `METRICS_API_KEY` instead of per-service keys — Reason:
  no `api_key_hash` column exists on `services` (also not in the
  locked six-table schema) — Tradeoff: narrower than the Blueprint's
  per-service design; tracked as `TECH DEBT: AUTH-002`, sufficient to
  prove the auth boundary works, not a claim that per-service keys are
  done.
- Rate limiter keyed by remote address (`get_remote_address`), not
  per-user/per-key — Reason: Section 2.4's contract table specifies
  the numeric limit per endpoint but not a partitioning key; IP-based
  is `slowapi`'s standard default for exactly this ambiguity —
  Tradeoff: a single IP shares its limit across all its users/agents;
  acceptable at current scale.

**CURRENT PHASE:** Phase 4 — Auth & Security — 100% complete for what
the locked contract specifies. GitHub HMAC (`POST /deployments/webhook`)
is correctly deferred to Phase 6, not a Phase 4 gap.

**OPEN BLOCKERS:**
- `TECH DEBT: AUTH-001` — Google OAuth exchange has never run against
  real Google endpoints (network egress blocked in every environment
  this has been tested in so far). Verify with a real Google Cloud
  Console test client before relying on this in staging/production.
- `TECH DEBT: AUTH-002` — shared metrics API key, not per-service.

**NEXT SESSION FIRST TASK:** Phase 5 — Ingestion Pipeline. Wire real
Celery dispatch for metric snapshots (currently persisted synchronously
in the request path; Blueprint's flow has the API ack fast and push
heavy work to a worker).

**BLUEPRINT DEVIATIONS THIS SESSION:** `users` table added (not in the
locked six-table list — see WHAT WAS BUILT above). No other deviations.

---

## Phase 3 — Database Layer

**WHAT WAS BUILT:**
- All 6 Blueprint tables migrated: `services`, `metric_snapshots`,
  `deployments`, `incidents`, `remediations`, `llm_call_log` — 7
  migrations, applied and reversibility-verified in both directions on
  a fresh Postgres 15 instance. No `remediation_rl_signal` table, no
  `embedding` column on `incidents` (both explicitly cut per Blueprint
  v2 Section 0).
- SQLAlchemy ORM models for every table, matching Section 2.3's column
  specs exactly (indexes, FKs, defaults). `incidents`' column list was
  prose-only in the Blueprint (no formal column table like the other
  five) — reconstructed and the reasoning documented directly in
  `app/incident_analysis/models.py`.
- Repository layer per feature module (`ServiceRepository`,
  `MetricSnapshotRepository`, etc.) — DB queries only, no business
  logic, matching Blueprint v2 Section 3.2's module dependency rules.
- Fixed a real circular import: `app.services` and `app.ingestion` had
  reversed dependencies (`services/routes.py` importing
  `MetricSnapshotService` from `ingestion`, while
  `ingestion/service.py` imported `ServiceService` from `services`).
  Resolved by moving the metric endpoints, their schemas, and their
  tests fully into `app.ingestion` — the dependency is now
  one-directional (`ingestion → services`, never back). API contract
  unaffected; only the module that owns the handlers changed.
- Live-verified the exact Week-3 done-criterion from Blueprint v2
  Section 4.3: a metric posted via `POST /services/:id/metrics` lands
  in Postgres and reads back correctly via `GET` — full HTTP → service
  → repository → DB → response round trip confirmed in ~50ms (locally)
  and reconfirmed independently on a separate machine, three orders of
  magnitude under the <5s target.

**DECISIONS MADE:**
- `MetricSnapshot.id` uses `BIGSERIAL`, not `UUID` — Reason: matches
  Blueprint v2 Section 2.3 exactly ("faster inserts than UUID at this
  write volume") — Tradeoff: none, this was explicitly specified.
- Test isolation via SAVEPOINT-wrapped transactions in `conftest.py`,
  rolled back after each test — Reason: real Postgres constraint
  behavior (unique, FK) needs a real transaction to test correctly,
  not a mock — Tradeoff: tests that deliberately trigger a constraint
  violation produce a benign `SAWarning` on cleanup (the SAVEPOINT is
  already aborted by Postgres before the fixture's own rollback runs);
  documented, not a bug.

**CURRENT PHASE:** Phase 3 — Database Layer — 100% complete.
`alembic check` confirms zero drift between the ORM models and the
live schema.

**OPEN BLOCKERS:** None for Phase 3 itself.

**NEXT SESSION FIRST TASK:** (superseded — Phase 4 was completed in the
same session; see above.)

**BLUEPRINT DEVIATIONS THIS SESSION:** None beyond the `users` table
addition, which is a Phase 4 concern (the migration was authored in
this phase's session to keep the migration chain in order, but the
table itself exists to serve Phase 4's auth flow).

---

## Phases 1–2 — Repository Foundation & Backend Skeleton

See prior commit history for full detail. Summary: 4-service
Docker Compose (postgres, redis, api, worker), split multi-stage
Dockerfile (production image excludes dev/test dependencies), 3-stage
GitHub Actions CI (test → build/push → deploy — migration step added
in the Phase 3/4 session, see below), all 13 route stubs registered
with the standard response envelope, fail-fast config validation.

**TECH DEBT FIXED IN THE PHASE 3/4 SESSION (carried forward from
Phase 2):**
- CI never ran `alembic upgrade head` before the test suite — a
  pre-existing gap `conftest.py`'s own docstring assumed was already
  closed. Added as a dedicated CI step once Phase 4's new tests (the
  `users` table) were the first to depend on it explicitly.
- `StarletteHTTPException` and `RequestValidationError` now both route
  through the standard envelope (404/405/422 previously leaked
  FastAPI's default `{"detail": "..."}` shape instead of
  `{"success": false, "error": {...}}"`).
