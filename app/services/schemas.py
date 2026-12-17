"""Pydantic schemas for service routes (Blueprint v2 Section 2.4).

Boundary validation (R-31): name length and environment values are
enforced here, before the service layer or DB is touched. Limits mirror
the services table: name VARCHAR(100), environment in the Blueprint 2.3
set (production, staging, development).
"""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

SERVICE_NAME_MAX_LENGTH = 100


class ServiceCreate(BaseModel):
    """Request body for POST /services."""

    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=SERVICE_NAME_MAX_LENGTH)
    environment: Literal["production", "staging", "development"] = "production"


class ServiceResponse(BaseModel):
    """A single service record."""

    model_config = {"from_attributes": True}

    id: UUID
    name: str
    environment: str
    baseline_cpu: float
    baseline_memory: float
    baseline_error_rate: float
    created_at: datetime
    updated_at: datetime


class ServiceListResponse(BaseModel):
    """Response payload for GET /services."""

    services: list[ServiceResponse]
