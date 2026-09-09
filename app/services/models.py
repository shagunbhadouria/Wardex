"""SQLAlchemy model for the `services` table (Blueprint v2 Section 2.3).

Tracks every connected service. All other tables reference this one via
FK — build order matters here (R-70): this is the first table because
metric_snapshots, deployments, incidents, remediations, and
llm_call_log all depend on service_id existing first.
"""

import uuid

from sqlalchemy import Column, DateTime, Float, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func

from app.database import Base


class Service(Base):
    """A connected service being monitored (e.g. "payment-service")."""

    __tablename__ = "services"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=func.gen_random_uuid(),
    )
    name = Column(String(100), nullable=False, unique=True)
    environment = Column(String(20), nullable=False, server_default="production")
    baseline_cpu = Column(Float, nullable=False, server_default="0")
    baseline_memory = Column(Float, nullable=False, server_default="0")
    baseline_error_rate = Column(Float, nullable=False, server_default="0")
    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
