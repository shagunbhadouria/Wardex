"""GitHub webhook HMAC-SHA256 signature verification (Blueprint v2
Section 2.4: "GitHub HMAC" auth on POST /deployments/webhook;
Section 2.5's A02 coverage: "JWT signed RS256; refresh tokens hashed;
API keys SHA-256" — same constant-time-comparison principle applied to
webhook signatures here).

GitHub signs the raw request body with HMAC-SHA256 using the shared
secret configured on the repo's webhook settings, sent as the
X-Hub-Signature-256 header (format: "sha256=<hex digest>"). This module
verifies that signature — it does not parse the payload; payload
parsing is app.deployment_risk.routes' job, kept separate so signature
verification can be tested and reasoned about independently of what a
given event type's JSON shape looks like.
"""

import hashlib
import hmac

from app.config import settings
from app.shared.errors import SentinelError


class InvalidSignatureError(SentinelError):
    """Raised when the GitHub webhook signature is missing or doesn't
    match — matches the locked contract's INVALID_SIGNATURE error code
    for POST /deployments/webhook (Blueprint v2 2.4)."""

    def __init__(self, message: str = "Invalid webhook signature.") -> None:
        super().__init__(message=message, code="INVALID_SIGNATURE", status_code=401)


def verify_github_signature(raw_body: bytes, signature_header: str | None) -> None:
    """Raises InvalidSignatureError if signature_header doesn't match
    an HMAC-SHA256 of raw_body using settings.GITHUB_WEBHOOK_SECRET.

    Uses hmac.compare_digest — constant-time comparison, not `==` —
    for the same reason app.auth.dependencies._hash_api_key compares
    SHA-256 hashes rather than raw secrets: a naive string comparison
    that short-circuits on the first differing byte leaks timing
    information an attacker could use to guess the correct signature
    byte-by-byte (R-54's "these are not advanced security — they are
    table stakes" standard applies here as much as to SQL injection).

    Fails closed (R-51/A02 pattern, same as require_api_key): an
    unconfigured secret must never mean "accept any signature."
    """
    if not settings.GITHUB_WEBHOOK_SECRET:
        raise InvalidSignatureError(
            message="GitHub webhook verification is not configured."
        )

    if not signature_header or not signature_header.startswith("sha256="):
        raise InvalidSignatureError(message="Missing or malformed signature header.")

    expected_digest = hmac.new(
        settings.GITHUB_WEBHOOK_SECRET.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    provided_digest = signature_header.removeprefix("sha256=")

    if not hmac.compare_digest(expected_digest, provided_digest):
        raise InvalidSignatureError()
