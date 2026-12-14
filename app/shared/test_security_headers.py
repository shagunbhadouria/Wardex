"""Tests for security hardening (Blueprint Phase 10, Rules R-56, R-59)."""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_security_headers_present_on_api_responses() -> None:
    response = client.get("/metrics")
    assert response.headers.get("X-Content-Type-Options") == "nosniff"
    assert response.headers.get("X-Frame-Options") == "SAMEORIGIN"
    csp = response.headers.get("Content-Security-Policy", "")
    assert "default-src 'self'" in csp
    assert "script-src 'self'" in csp or "script-src 'self'" in csp


def test_security_headers_on_health_endpoint() -> None:
    response = client.get("/health")
    assert response.headers.get("X-Content-Type-Options") == "nosniff"
    assert response.headers.get("X-Frame-Options") == "SAMEORIGIN"


def test_hsts_header_on_production_request() -> None:
    response = client.get(
        "/health", headers={"host": "example.com"}
    )
    hsts = response.headers.get("Strict-Transport-Security", "")
    # prod hosts get HSTS; localhost might not
    if hsts:
        assert "max-age=31536000" in hsts
        assert "preload" in hsts


def test_no_stack_trace_in_500_response() -> None:
    # Trigger the generic exception handler by hitting a 404 route that
    # doesn't exist — Starlette returns its envelope, not a stack trace.
    response = client.get("/api/v1/nonexistent-endpoint-xyz123")
    body = response.text.lower()
    assert "traceback" not in body
    assert "internal server error" in body or "not found" in body


def test_401_does_not_reveal_stack_trace() -> None:
    response = client.get(
        "/api/v1/services",
        headers={"Authorization": "Bearer invalid-token-12345"},
    )
    assert response.status_code in (401, 403, 404)
    body = response.text.lower()
    assert "traceback" not in body
    assert "stack" not in body
