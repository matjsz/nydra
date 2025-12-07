import os
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """
    Adds common security headers. Safe defaults; adjust as needed for your deployment.
    """

    async def dispatch(self, request, call_next):
        response: Response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault(
            "Permissions-Policy",
            "camera=(), microphone=(), geolocation=(), fullscreen=()",
        )
        # swagger UI uses inline scripts/styles; relax CSP for docs endpoints unless overridden.
        if request.url.path in ("/docs", "/docs/index.html", "/redoc"):
            csp = ""
        else:
            csp = os.getenv(
                "CONTENT_SECURITY_POLICY",
                "default-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'self';",
            )
        response.headers.setdefault("Content-Security-Policy", csp)
        return response
