"""Tests for app.deployment_risk.payload_parser (Rule R-44, R-45).

Payload fixtures below match GitHub's documented push event shape
(confirmed via GitHub's webhook payload docs during this phase's
implementation, not guessed) — trimmed to the fields this parser
actually reads, not a full realistic payload, since the extra noise
wouldn't make the test more meaningful.
"""

from datetime import datetime, timezone

import pytest

from app.deployment_risk.payload_parser import compute_time_features, parse_push_payload
from app.shared.errors import ValidationError


def _push_payload(**overrides) -> dict:
    base = {
        "ref": "refs/heads/main",
        "head_commit": {
            "id": "abc123def456",  # pragma: allowlist secret
            "author": {"name": "Jane Dev", "email": "jane@example.com"},
            "added": ["app/foo.py"],
            "removed": [],
            "modified": ["app/bar.py", "app/baz.py"],
        },
        "sender": {"login": "janedev"},
    }
    base.update(overrides)
    return base


def test_parse_push_payload_extracts_commit_and_author() -> None:
    parsed = parse_push_payload(_push_payload())

    assert parsed.commit_sha == "abc123def456"  # pragma: allowlist secret
    assert parsed.author_github == "janedev"


def test_parse_push_payload_counts_unique_changed_files() -> None:
    parsed = parse_push_payload(_push_payload())

    # added=["app/foo.py"] + modified=["app/bar.py","app/baz.py"] = 3 unique
    assert parsed.files_changed == 3


def test_parse_push_payload_deduplicates_files_across_lists() -> None:
    payload = _push_payload(
        head_commit={
            "id": "xyz",
            "author": {"name": "A", "email": "a@example.com"},
            "added": ["shared.py"],
            "removed": [],
            "modified": ["shared.py"],  # same file in both lists
        }
    )
    parsed = parse_push_payload(payload)

    assert parsed.files_changed == 1


def test_parse_push_payload_rejects_null_head_commit() -> None:
    """Real GitHub behavior: branch/tag deletion pushes send
    head_commit: null."""
    payload = _push_payload(head_commit=None)

    with pytest.raises(ValidationError):
        parse_push_payload(payload)


def test_parse_push_payload_rejects_missing_commit_sha() -> None:
    payload = _push_payload(
        head_commit={
            "author": {"name": "A"},
            "added": [],
            "removed": [],
            "modified": [],
        }
    )

    with pytest.raises(ValidationError):
        parse_push_payload(payload)


def test_parse_push_payload_rejects_commit_sha_exceeding_varchar_limit() -> None:
    """Real bug found during Phase 6 error review, confirmed live before
    this check existed: the deployments.commit_sha column is
    VARCHAR(40) (sized for SHA-1), but GitHub has SHA-256 repositories
    where commit hashes are 64 characters. Without this check, such a
    payload parsed cleanly and then crashed deep in
    DeploymentRepository.create() with an unhandled
    psycopg2.errors.StringDataRightTruncation — a raw 500 leaking a SQL
    fragment, not a clean VALIDATION_ERROR at the boundary (R-31,
    R-59)."""
    payload = _push_payload(
        head_commit={
            "id": "a" * 64,
            "author": {"name": "A"},
            "added": ["x.py"],
            "removed": [],
            "modified": [],
        }
    )

    with pytest.raises(ValidationError):
        parse_push_payload(payload)


def test_parse_push_payload_rejects_missing_sender() -> None:
    payload = _push_payload(sender={})

    with pytest.raises(ValidationError):
        parse_push_payload(payload)


def test_parse_push_payload_uses_sender_login_not_commit_author_name() -> None:
    """Deliberate distinction: sender.login (actual GitHub account that
    pushed) is used, not head_commit.author.name (which could be a
    different person's commit being force-pushed by someone else)."""
    payload = _push_payload(
        head_commit={
            "id": "abc",
            "author": {"name": "Someone Else", "email": "other@example.com"},
            "added": [],
            "removed": [],
            "modified": [],
        },
        sender={"login": "actual_pusher"},
    )
    parsed = parse_push_payload(payload)

    assert parsed.author_github == "actual_pusher"


def test_compute_time_features_returns_utc_hour_and_weekday() -> None:
    # Wednesday, 2026-01-14 15:30 UTC — Python's weekday() is 0=Monday,
    # so Wednesday = 2.
    fixed_time = datetime(2026, 1, 14, 15, 30, tzinfo=timezone.utc)

    hour, day_of_week = compute_time_features(fixed_time)

    assert hour == 15
    assert day_of_week == 2


def test_load_json_object_accepts_object() -> None:
    from app.deployment_risk.payload_parser import load_json_object

    assert load_json_object(b'{"a": 1}') == {"a": 1}


@pytest.mark.parametrize("body", [b"", b"{not json", b"null", b"[]", b'"str"', b"42"])
def test_load_json_object_rejects_bad_bodies(body: bytes) -> None:
    from app.deployment_risk.payload_parser import load_json_object

    with pytest.raises(ValidationError):
        load_json_object(body)
