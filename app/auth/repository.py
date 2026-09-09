"""Repository for the `users` table (Blueprint v2 3.2: repository pattern).

All DB access for this feature goes through here — routes and any
future service-layer logic must not write SQL/ORM queries directly
(R-70, 3.2 "service layer never writes SQL directly").
"""

from typing import Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.auth.models import User


class UserRepository:
    """Repository for User — CRUD matching what auth actually needs."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, user_id: UUID) -> Optional[User]:
        return self.db.query(User).filter(User.id == user_id).first()

    def get_by_google_sub(self, google_sub: str) -> Optional[User]:
        return self.db.query(User).filter(User.google_sub == google_sub).first()

    def count_all(self) -> int:
        """Used to decide whether a newly-created user is the first
        registered user (Blueprint v2 Section 2.5: "First registered
        user, manually promoted" to admin — this is the automated
        equivalent of that manual step, applied at the moment there are
        zero existing users, not to every subsequent signup).
        """
        return self.db.query(User).count()

    def create(
        self, *, google_sub: str, email: str, name: Optional[str], role: str
    ) -> User:
        user = User(google_sub=google_sub, email=email, name=name, role=role)
        self.db.add(user)
        self.db.commit()
        self.db.refresh(user)
        return user

    def update_profile(self, user: User, *, email: str, name: Optional[str]) -> User:
        """Updates the mutable profile fields on repeat sign-in.

        Google's exchange response is the source of truth for email/name
        on every login (Blueprint v2 Section 2.5: "create/update user")
        — role is deliberately excluded here, since role changes are an
        admin action, never something a user's own OAuth re-login should
        silently overwrite.
        """
        user.email = email  # type: ignore[assignment]  # TYPE-002
        user.name = name  # type: ignore[assignment]  # TYPE-002
        self.db.commit()
        self.db.refresh(user)
        return user
