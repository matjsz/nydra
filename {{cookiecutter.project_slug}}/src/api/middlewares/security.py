import os
import time
from fastapi import Request
from fastapi.responses import JSONResponse
from dotenv import load_dotenv

from src.api.security.key_store import KeyStore
from src.api.security.rate_limit import (
    rate_limiter,
    RATE_LIMIT_DECISIONS,
    KEY_USAGE_COUNTER,
    KEY_USAGE_BY_KEY_COUNTER,
    GLOBAL_RATE_LIMIT_PER_SEC,
    IP_RATE_LIMIT_PER_SEC,
)

load_dotenv()
APP_KEY = os.getenv("APP_KEY")


def api_key_middleware_factory(key_store: KeyStore):
    async def api_key_middleware(request: Request, call_next):
        # allow public endpoints
        if request.url.path in (
            "/health",
            "/metrics",
            "/docs",
            "/redoc",
            "/openapi.json",
        ):
            return await call_next(request)

        # allow App Key for issuance endpoint
        if request.url.path == "/auth/key" and APP_KEY:
            app_key_header = request.headers.get("X-App-Key")
            if app_key_header and app_key_header == APP_KEY:
                request.state.api_role = "app"
                return await call_next(request)

        try:
            api_key = request.headers.get("X-API-Key")
            if not api_key:
                return JSONResponse(
                    status_code=401,
                    content={
                        "error": "missing-api-key",
                        "message": "API key missing (use X-API-Key).",
                    },
                )

            key_info = key_store.validate_key(api_key)
            if not key_info:
                return JSONResponse(
                    status_code=403,
                    content={
                        "error": "invalid-api-key",
                        "message": "Invalid or inactive API key.",
                    },
                )

            now_ts = time.time()
            if key_info.valid_from and now_ts < key_info.valid_from:
                return JSONResponse(
                    status_code=403,
                    content={
                        "error": "not-yet-valid",
                        "message": "API key not yet valid.",
                    },
                )
            if key_info.expires_at and now_ts > key_info.expires_at:
                return JSONResponse(
                    status_code=403,
                    content={"error": "expired-api-key", "message": "API key expired."},
                )

            # global and IP-level limits if configured
            ip = request.client.host if request.client else None
            if GLOBAL_RATE_LIMIT_PER_SEC:
                if not rate_limiter.allow_global(
                    GLOBAL_RATE_LIMIT_PER_SEC, endpoint=request.url.path
                ):
                    RATE_LIMIT_DECISIONS.labels(
                        scope="global",
                        outcome="deny",
                        endpoint=request.url.path,
                        backend=rate_limiter.backend,
                    ).inc()
                    return JSONResponse(
                        status_code=429,
                        content={
                            "error": "rate-limit-exceeded",
                            "message": "Global rate limit exceeded.",
                        },
                    )
                RATE_LIMIT_DECISIONS.labels(
                    scope="global",
                    outcome="allow",
                    endpoint=request.url.path,
                    backend=rate_limiter.backend,
                ).inc()

            if IP_RATE_LIMIT_PER_SEC and ip:
                if not rate_limiter.allow_ip(
                    ip, IP_RATE_LIMIT_PER_SEC, endpoint=request.url.path
                ):
                    RATE_LIMIT_DECISIONS.labels(
                        scope="ip",
                        outcome="deny",
                        endpoint=request.url.path,
                        backend=rate_limiter.backend,
                    ).inc()
                    return JSONResponse(
                        status_code=429,
                        content={
                            "error": "rate-limit-exceeded",
                            "message": "IP rate limit exceeded.",
                        },
                    )
                RATE_LIMIT_DECISIONS.labels(
                    scope="ip",
                    outcome="allow",
                    endpoint=request.url.path,
                    backend=rate_limiter.backend,
                ).inc()

            # per-key limit
            if key_info.rate_limit_per_sec:
                allowed = rate_limiter.allow(
                    key_id=key_info.id,
                    rate_limit_per_sec=key_info.rate_limit_per_sec,
                    endpoint=request.url.path,
                    ip=ip,
                )

                if not allowed:
                    RATE_LIMIT_DECISIONS.labels(
                        scope="key",
                        outcome="deny",
                        endpoint=request.url.path,
                        backend=rate_limiter.backend,
                    ).inc()
                    return JSONResponse(
                        status_code=429,
                        content={
                            "error": "rate-limit-exceeded",
                            "message": "Rate limit exceeded for this API key.",
                        },
                    )
                RATE_LIMIT_DECISIONS.labels(
                    scope="key",
                    outcome="allow",
                    endpoint=request.url.path,
                    backend=rate_limiter.backend,
                ).inc()

            # injects context
            request.state.api_role = key_info.role
            request.state.api_key_id = key_info.id
            KEY_USAGE_COUNTER.labels(
                role=key_info.role, endpoint=request.url.path
            ).inc()
            KEY_USAGE_BY_KEY_COUNTER.labels(
                key_id=str(key_info.id), endpoint=request.url.path
            ).inc()

            return await call_next(request)

        except Exception as e:
            return JSONResponse(
                status_code=500,
                content={
                    "error": "internal-auth-error",
                    "message": "Internal authentication middleware error.",
                    "details": str(e),
                },
            )

    return api_key_middleware
