import json
import time
import uuid

from fastapi import Request


async def log_request(request: Request, call_next):
    """
    JSON-structured logging middleware.
    """
    trace_id = str(uuid.uuid4())
    start = time.time()

    response = await call_next(request)

    elapsed_ms = (time.time() - start) * 1000.0

    log = {
        "trace_id": trace_id,
        "method": request.method,
        "path": request.url.path,
        "status": response.status_code,
        "latency_ms": round(elapsed_ms, 2),
        "client_ip": request.client.host if request.client else None,
    }

    # OTEL trace/span propagation if available
    try:
        from opentelemetry import trace

        span = trace.get_current_span()
        ctx = span.get_span_context()
        if ctx and ctx.trace_id:
            log["otel_trace_id"] = format(ctx.trace_id, "032x")
            log["otel_span_id"] = format(ctx.span_id, "016x")
    except Exception:
        pass

    # scrub sensitive headers if needed; extend this list for PII in payloads.
    sensitive_headers = ["authorization", "x-api-key", "x-app-key"]
    headers = {
        k: ("***" if k.lower() in sensitive_headers else v)
        for k, v in request.headers.items()
    }
    log["headers"] = headers

    print(json.dumps(log, ensure_ascii=False))

    return response
