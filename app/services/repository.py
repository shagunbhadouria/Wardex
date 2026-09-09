"""Repository for the `services` table (Blueprint v2 3.2: repository pattern).

All DB access for this feature goes through here — routes and any
future service-layer logic must not write SQL/ORM queries directly
(R-70, 3.2 "service layer never writes SQL directly").
"""

from typing import Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.services.models import Service


class ServiceRepository:
    """Repository for Service — CRUD matching what the routes actually need."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def list_all(self) -> list[Service]:
        return self.db.query(Service).order_by(Service.name).all()

    def get_by_id(self, service_id: UUID) -> Optional[Service]:
        return self.db.query(Service).filter(Service.id == service_id).first()

    def get_by_name(self, name: str) -> Optional[Service]:
        return self.db.query(Service).filter(Service.name == name).first()

    def create(self, *, name: str, environment: str) -> Service:
        service = Service(name=name, environment=environment)
        self.db.add(service)
        self.db.commit()
        self.db.refresh(service)
        return service
