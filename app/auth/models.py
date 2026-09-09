"""SQLAlchemy model for the `users` table.

TECH DEBT: DB-005 — the Blueprint's Section 2.3 table list ("Six tables
total: services, metric_snapshots, deployments, incidents, remediations,
llm_call_log") never includes a users table, yet Section 2.5's
Authentication Strategy explicitly requires "create/update user in
PostgreSQL" on every Google OAuth exchange, and its RBAC table assigns
a `role` per user ("First registered user, manually promoted" to
admin). This is the same category of gap as incident_analysis/models.py
documents for the incidents table — reconstructed here rather than
silently invented, per R-08/CR-03. Sources used:

  - id, email, role, created_at/updated_at: match every other table's
    established conventions in this schema (UUID PK via gen_random_uuid,
    TIMESTAMPTZ audit columns).
  - google_sub: Google's OAuth userinfo response identifies the account
    by a stable `sub` claim, not by email (a user's email can change in
    Google's system; sub cannot). Section 2.5 says "create/update user"
    keyed off the Google exchange — google_sub is the correct natural
    key for that upsert, with email kept as a separate, updatable field.
  - role: VARCHAR, not a Postgres ENUM — consistent with how
    incidents.status/severity were already left as VARCHAR rather than
    an invented enum (incident_analysis/models.py's own reasoning).
    Default "engineer" per Section 2.5's RBAC table ("All other
    authenticated users" get engineer — admin requires manual
    promotion, never a self-assigned default).
  - No refresh_token / token columns on this table: Section 2.5 stores
    refresh tokens in Redis with blacklist support, not Postgres — this
    table only tracks identity and role, matching that split.

This reasoning is logged in the Decision Register (Blueprint v2 Part 07)
per R-08/CR-03, same as every other cross-cutting decision this session.
"""

import uuid

from sqlalchemy import Boolean, Column, DateTime, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func

from app.database import Base


class User(Base):
    """An authenticated user, created/updated on each Google OAuth exchange."""

    __tablename__ = "users"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=func.gen_random_uuid(),
    )
    # Google's stable OAuth subject identifier — the natural key for the
    # "create/update user" upsert on every /auth/google exchange
    # (Blueprint v2 Section 2.5). Not email: emails can change upstream.
    google_sub = Column(String(255), nullable=False, unique=True)
    email = Column(String(255), nullable=False)
    name = Column(String(255), nullable=True)
    # admin | engineer | service_agent — VARCHAR not ENUM, consistent
    # with incidents.status/severity's precedent in this schema.
    # Default "engineer" per the RBAC table: only the first registered
    # user is manually promoted to admin, never a self-assigned default.
    role = Column(String(20), nullable=False, server_default="engineer")
    is_active = Column(Boolean, nullable=False, server_default="true")
    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
