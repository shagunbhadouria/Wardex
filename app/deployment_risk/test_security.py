"""Tests for app.deployment_risk.security (Rule R-44, R-45, R-54)."""

import hashlib
import hmac

import pytest

from app.config import settings
from app.deployment_risk.security import InvalidSignatureError, verify_github_signature


@pytest.fixture(autouse=True)
def _set_webhook_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "GITHUB_WEBHOOK_SECRET", "test_webhook_secret_12345")


def _sign(body: bytes, secret: str = "test_webhook_secret_12345") -> str:
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def test_verify_github_signature_accepts_valid_signature() -> None:
    body = b'{"ref": "refs/heads/main"}'
    signature = _sign(body)

    verify_github_signature(body, signature)  # does not raise


def test_verify_github_signature_rejects_wrong_secret() -> None:
    body = b'{"ref": "refs/heads/main"}'
    signature = _sign(body, secret="wrong_secret")

    with pytest.raises(InvalidSignatureError):
        verify_github_signature(body, signature)


def test_verify_github_signature_rejects_tampered_body() -> None:
    body = b'{"ref": "refs/heads/main"}'
    signature = _sign(body)
    tampered_body = b'{"ref": "refs/heads/evil"}'

    with pytest.raises(InvalidSignatureError):
        verify_github_signature(tampered_body, signature)


def test_verify_github_signature_rejects_missing_header() -> None:
    with pytest.raises(InvalidSignatureError):
        verify_github_signature(b"{}", None)


def test_verify_github_signature_rejects_malformed_header() -> None:
    with pytest.raises(InvalidSignatureError):
        verify_github_signature(b"{}", "not-a-valid-signature-format")


def test_verify_github_signature_rejects_sha1_prefix() -> None:
    """GitHub also sends a legacy X-Hub-Signature (SHA1) header — this
    receiver only accepts the SHA256 variant, matching the locked
    contract's "GitHub HMAC" auth without specifying SHA1 fallback
    support the codebase never asked for."""
    body = b"{}"
    digest = hmac.new(b"test_webhook_secret_12345", body, hashlib.sha1).hexdigest()

    with pytest.raises(InvalidSignatureError):
        verify_github_signature(body, f"sha1={digest}")


def test_verify_github_signature_fails_closed_when_unconfigured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An empty/unconfigured GITHUB_WEBHOOK_SECRET must never mean
    'accept any signature' — same fail-closed posture as
    app.auth.dependencies.require_api_key."""
    monkeypatch.setattr(settings, "GITHUB_WEBHOOK_SECRET", "")
    body = b"{}"
    signature = _sign(body, secret="")

    with pytest.raises(InvalidSignatureError):
        verify_github_signature(body, signature)
