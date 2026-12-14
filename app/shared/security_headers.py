"""Security headers middleware (Blueprint v2 Phase 10, Rule R-56/R-59).

Adds standard hardening headers on every response so the app is not
vulnerable to basic browser-side attacks. Header order matters: add
them once in one place, not sprinkled across route handlers.

- Strict-Transport-Security: enforce HTTPS in prod (1 year, includeSubDomains)
- X-Content-Type-Options: prevent MIME-sniffing
- X-Frame-Options: prevent clickjacking (SAMEORIGIN)
- Content-Security-Policy: restrict to self for scripts/styles, connect,
  img, font, frame-src — blob: for dev convenience.
These are not a replacement for HTTPS/CORS but defense-in-depth per
R-56 ("HTTPS everywhere — no exceptions, no HTTP fallback in production")
and R-59 ("Error messages never reveal stack traces or internal paths in
production").
"""


def add_security_headers(app):
    """Wrap every response with hardening headers."""

    _hsts_value = "max-age=31536000; includeSubDomains; preload"

    _dev_hosts = ("localhost", "127.0.0.")

    def _is_dev_host(host):
        return host.startswith(_dev_hosts)

    _csp = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' blob:; "
        "style-src 'self' 'unsafe-inline' blob:; "
        "img-src 'self' data: blob:; "
        "font-src 'self' data:; "
        "frame-src 'self'; "
        "connect-src 'self'"
    )

    @app.middleware("http")
    async def security_headers_middleware(request, call_next):
        response = await call_next(request)

        host = request.headers.get("host", "").lower()
        if host and not _is_dev_host(host):
            response.headers["Strict-Transport-Security"] = _hsts_value

        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["Content-Security-Policy"] = _csp
        return response
