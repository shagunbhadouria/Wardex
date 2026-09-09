"""Service layer for the services feature (Blueprint v2 3.2).

Business logic lives here — routes call this, never repositories
directly (R-70: route -> service -> repository -> database).
"""

from typing import Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.services.models import Service
from app.services.repository import ServiceRepository
from app.shared.errors import ValidationError
from app.shared.logging import logger


class ServiceService:
    """Business logic for creating and listing services."""

    def __init__(self, db: Session) -> None:
        self.repo = ServiceRepository(db)

    def list_services(self) -> list[Service]:
        return self.repo.list_all()

    def create_service(self, *, name: str, environment: str) -> Service:
        """Creates a new service.

        Raises ValidationError (VALIDATION_ERROR, 400) if a service with
        this name already exists — the DB's own UNIQUE constraint on
        `name` would also catch this as an IntegrityError, but checking
        first gives a clean, documented error code (R-30) instead of a
        raw DB exception leaking into the response.
        """
        existing: Optional[Service] = self.repo.get_by_name(name)
        if existing is not None:
            raise ValidationError(
                message=f"A service named '{name}' already exists.",
                fields=[{"field": "name", "issue": "must be unique"}],
            )

        service = self.repo.create(name=name, environment=environment)
        logger.info(
            "service.created",
            service_id=str(service.id),
            name=service.name,
            environment=service.environment,
        )
        return service

    def get_service_or_404(self, service_id: UUID) -> Service:
        """Fetches a service by ID, raising NotFoundError if it doesn't exist.

        Not called by any route yet in this vertical slice (no GET
        /services/:id endpoint exists per the locked 2.4 contract — only
        GET /services/:id/metrics does), but real, tested infrastructure
        for the metrics endpoints below, which need to validate the
        service actually exists before accepting/returning metrics for
        it.
        """
        from app.shared.errors import NotFoundError

        service = self.repo.get_by_id(service_id)
        if service is None:
            raise NotFoundError(message=f"Service {service_id} not found.")
        return service
