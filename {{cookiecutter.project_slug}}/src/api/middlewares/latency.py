import time
from fastapi import Request
from prometheus_client import Counter, Histogram

REQUEST_COUNT = Counter(
    "ml_http_requests_total",
    "Total amount of HTTP requistions per method, path and status",
    ["method", "path", "status"],
)

REQUEST_LATENCY = Histogram(
    "ml_http_request_latency_seconds",
    "Latency of HTTP requisitions",
    ["path"],
    buckets=[0.001, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2],
)

MODEL_INFERENCES = Counter(
    "ml_model_inferences_total",
    "Total amount of inferences per model alias and endpoint",
    ["alias", "endpoint"],
)

MODEL_SHADOW_INFERENCES = Counter(
    "ml_model_shadow_inferences_total",
    "Total shadow executions (challenger run, champion response)",
    ["endpoint"],
)

MODEL_INFERENCE_ERRORS = Counter(
    "ml_model_inference_errors_total",
    "Model inference errors per alias and endpoint",
    ["alias", "endpoint"],
)


async def latency_middleware(request: Request, call_next):
    """
    Middleware that fills Prometheus' metrics:
    - Requests count
    - Latency per path
    """
    start = time.time()
    response = await call_next(request)
    elapsed = time.time() - start

    path = request.url.path
    method = request.method
    status = response.status_code

    REQUEST_COUNT.labels(method=method, path=path, status=str(status)).inc()
    REQUEST_LATENCY.labels(path=path).observe(elapsed)

    return response
