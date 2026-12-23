"""Boundary validation tests for ServiceCreate (BUG-004/005/006)."""

import pytest
from pydantic import ValidationError

from app.services.schemas import SERVICE_NAME_MAX_LENGTH, ServiceCreate


def test_valid_payload_accepted():
    s = ServiceCreate(name="payment-service", environment="staging")
    assert s.name == "payment-service"
    assert s.environment == "staging"


def test_environment_defaults_to_production():
    assert ServiceCreate(name="x").environment == "production"


def test_invalid_environment_rejected():
    with pytest.raises(ValidationError):
        ServiceCreate(name="x", environment="banana")


@pytest.mark.parametrize("bad_name", ["", "   ", "\t\n"])
def test_empty_or_whitespace_name_rejected(bad_name):
    with pytest.raises(ValidationError):
        ServiceCreate(name=bad_name)


def test_name_at_max_length_accepted():
    assert ServiceCreate(name="a" * SERVICE_NAME_MAX_LENGTH)


def test_name_over_max_length_rejected():
    with pytest.raises(ValidationError):
        ServiceCreate(name="a" * (SERVICE_NAME_MAX_LENGTH + 1))


def test_name_is_stripped():
    assert ServiceCreate(name="  padded  ").name == "padded"
