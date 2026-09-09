"""Shared pytest fixtures for tests that need a real database connection.

TECH DEBT: DB-002 — this fixture wraps each test in a transaction that's
rolled back afterward, so tests never persist data or leak between each
other. It does NOT create/drop the schema — that's alembic's job. CI and
local runs must run `alembic upgrade head` against the test database
before pytest, same as this file's own docstring assumes. If a future
contributor adds a test that calls db_session.commit() expecting it to
survive across two separate test functions, it won't — that's
intentional isolation, not a bug.
"""

from typing import Generator

import pytest
from sqlalchemy import event
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, SessionTransaction, sessionmaker

from app.database import engine


@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    """Yields a Session bound to a transaction that's rolled back after the test.

    Uses a SAVEPOINT-based pattern so code under test can call
    session.commit() freely (as real request-handling code does) without
    actually persisting anything past the end of the test.
    """
    connection: Connection = engine.connect()
    outer_transaction = connection.begin()

    test_session_factory = sessionmaker(bind=connection)
    session = test_session_factory()
    session.begin_nested()

    def _restart_savepoint_on_release(
        sess: Session, transaction: SessionTransaction | None
    ) -> None:
        if transaction is None:
            return
        is_release_of_our_savepoint = (
            transaction.nested
            and transaction._parent is not None
            and not transaction._parent.nested
        )
        if is_release_of_our_savepoint:
            sess.begin_nested()

    event.listen(session, "after_transaction_end", _restart_savepoint_on_release)

    try:
        yield session
    finally:
        event.remove(session, "after_transaction_end", _restart_savepoint_on_release)
        session.close()
        outer_transaction.rollback()
        connection.close()
