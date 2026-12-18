"""Pydantic schemas for the chaos injection route (Blueprint v2 Section 2.4)."""

from datetime import datetime
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


# BUG-017/018: bound the scenario length. An unbounded value set a
# multi-decade Redis TTL; a negative one crashed the call with a 500.
CHAOS_MAX_DURATION_SECONDS = 3600


class ChaosInjectRequest(BaseModel):
    """Request body for POST /chaos/inject."""

    scenario: str
    service_id: UUID
    duration_seconds: int = Field(default=60, ge=1, le=CHAOS_MAX_DURATION_SECONDS)


class ChaosInjectResponse(BaseModel):
    """Response payload for POST /chaos/inject."""

    scenario_id: UUID = Field(default_factory=uuid4)
    started_at: datetime
