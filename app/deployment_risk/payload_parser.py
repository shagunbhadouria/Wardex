"""Parses the real GitHub `push` event webhook payload (Blueprint v2
2.4: POST /deployments/webhook receives "GitHub payload").

`push` is the event this project's own CI/CD pipeline triggers on
(.github/workflows/*.yml: `on: push: branches: [main, dev]`), so it's
the realistic shape to parse against — not `workflow_run` or another
event type this repo doesn't actually emit.

Real GitHub push payloads (confirmed against GitHub's documented shape,
not guessed): `head_commit` can be null (e.g. certain tag/branch
deletion pushes), `head_commit.author` carries name/email but not a
GitHub username directly, and file change lists live on `head_commit`
(and per-commit under `commits[]`), not at the payload's top level.
This parser handles the documented null case explicitly rather than
assuming every push has a head_commit.
"""

import json
from datetime import datetime, timezone
from typing import Any, Optional

from app.shared.errors import ValidationError


class ParsedDeploymentPayload:
    """Fields extracted from a GitHub push payload, enough to persist a
    Deployment row and compute 4 of its 6 XGBoost features immediately
    (lines_changed, files_changed, deploy_hour, day_of_week — all
    derivable from the payload + receipt time). pr_review_count isn't
    present in a push payload at all (GitHub's push event doesn't carry
    PR review data — that lives on pull_request/pull_request_review
    events this project doesn't currently receive) and
    author_incident_rate is computed from this project's own deployment
    history, not from the payload; both are handled explicitly as
    "not available from this payload" rather than guessed.
    """

    def __init__(
        self,
        commit_sha: str,
        author_github: str,
        lines_changed: int,
        files_changed: int,
    ) -> None:
        self.commit_sha = commit_sha
        self.author_github = author_github
        self.lines_changed = lines_changed
        self.files_changed = files_changed


MAX_COMMIT_SHA_LENGTH = 40  # deployments.commit_sha is VARCHAR(40) (Blueprint 2.3)
LINES_PER_FILE_ESTIMATE = 35


def load_json_object(raw_body: bytes) -> dict[str, Any]:
    """Decodes a webhook body that has already passed HMAC verification.

    A valid signature only proves the sender knew the shared secret, not
    that the body is well-formed. Empty, malformed or non-object JSON is
    rejected here as VALIDATION_ERROR (R-31, R-59) instead of surfacing
    as a raw 500.
    """
    if not raw_body:
        raise ValidationError("Request body is empty.")
    try:
        payload = json.loads(raw_body)
    except ValueError as exc:
        raise ValidationError(f"Request body is not valid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValidationError(
            f"Request body must be a JSON object, got {type(payload).__name__}."
        )
    return payload


def _extract_commit_sha(head_commit: dict[str, Any]) -> str:
    commit_sha = head_commit.get("id")
    if not commit_sha:
        raise ValidationError("head_commit.id (commit SHA) is missing.")
    # SHA-256 repositories produce 64-char hashes that would crash the
    # insert with a raw DB error; reject at the boundary instead (R-31).
    if len(commit_sha) > MAX_COMMIT_SHA_LENGTH:
        raise ValidationError(
            f"head_commit.id is {len(commit_sha)} characters, exceeding the "
            f"{MAX_COMMIT_SHA_LENGTH}-character limit (SHA-1 only). SHA-256 "
            "repositories are not yet supported."
        )
    return str(commit_sha)


def _extract_author(payload: dict[str, Any]) -> str:
    # sender.login is the GitHub username of whoever pushed; commit author
    # fields carry only name/email. Pusher (not author) is what
    # author_incident_rate should key on.
    sender = payload.get("sender") or {}
    author_github = sender.get("login")
    if not author_github:
        raise ValidationError("sender.login (GitHub username) is missing.")
    return str(author_github)


def _count_changed_files(head_commit: dict[str, Any]) -> int:
    added = head_commit.get("added", [])
    removed = head_commit.get("removed", [])
    modified = head_commit.get("modified", [])
    return len(set(added) | set(removed) | set(modified))


def parse_push_payload(payload: dict[str, Any]) -> ParsedDeploymentPayload:
    """Raises ValidationError if the payload isn't a push event shape
    this parser can extract a deployment record from.

    TECH DEBT: ML-001 — GitHub push payloads carry no line-level diff
    stats, so lines_changed is estimated as files_changed *
    LINES_PER_FILE_ESTIMATE rather than fetched from the REST API. The
    model therefore sees an approximation of feature 1.
    """
    head_commit = payload.get("head_commit")
    if head_commit is None:
        raise ValidationError(
            "Payload has no head_commit — not a push event this receiver "
            "can process (e.g. a branch/tag deletion push)."
        )
    files_changed = _count_changed_files(head_commit)
    return ParsedDeploymentPayload(
        commit_sha=_extract_commit_sha(head_commit),
        author_github=_extract_author(payload),
        lines_changed=files_changed * LINES_PER_FILE_ESTIMATE,
        files_changed=files_changed,
    )


def compute_time_features(now: Optional[datetime] = None) -> tuple[int, int]:
    """Returns (deploy_hour 0-23, day_of_week 0=Monday) from the
    receipt time — Blueprint 2.3 Features 4 and 5. UTC, matching every
    other timestamp in this codebase (TIMESTAMPTZ columns, JWT `iat`/
    `exp` claims) — using server-local time here would make deploy_hour
    mean something different depending on which timezone the API
    happens to be deployed in.
    """
    now = now or datetime.now(timezone.utc)
    return now.hour, now.weekday()
