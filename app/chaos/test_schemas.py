"""Duration bounds for ChaosInjectRequest (BUG-017/018)."""

import uuid

import pytest
from pydantic import ValidationError

from app.chaos.schemas import CHAOS_MAX_DURATION_SECONDS, ChaosInjectRequest

SID = uuid.uuid4()


def make(**kw):
    return ChaosInjectRequest(scenario="high-error-rate", service_id=SID, **kw)


def test_default_duration_accepted():
    assert make().duration_seconds == 60


@pytest.mark.parametrize("ok", [1, 60, CHAOS_MAX_DURATION_SECONDS])
def test_in_range_duration_accepted(ok):
    assert make(duration_seconds=ok).duration_seconds == ok


@pytest.mark.parametrize(
    "bad", [0, -1, -5, CHAOS_MAX_DURATION_SECONDS + 1, 999_999_999]
)
def test_out_of_range_duration_rejected(bad):
    with pytest.raises(ValidationError):
        make(duration_seconds=bad)
