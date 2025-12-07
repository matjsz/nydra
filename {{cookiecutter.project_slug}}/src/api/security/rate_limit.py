import os
import threading
import time
from typing import Dict
from loguru import logger
from prometheus_client import Counter

BACKEND = os.getenv("RATE_LIMIT_BACKEND", "local").lower()
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
REDIS_USE_SSL = os.getenv("REDIS_USE_SSL", "false").lower() == "true"
REDIS_SSL_CERTFILE = os.getenv("REDIS_SSL_CERTFILE")
REDIS_SSL_KEYFILE = os.getenv("REDIS_SSL_KEYFILE")
REDIS_SSL_CA = os.getenv("REDIS_SSL_CA")
GLOBAL_RATE_LIMIT_PER_SEC = float(os.getenv("GLOBAL_RATE_LIMIT_PER_SEC", "0") or 0)
IP_RATE_LIMIT_PER_SEC = float(os.getenv("IP_RATE_LIMIT_PER_SEC", "0") or 0)

RATE_LIMIT_DECISIONS = Counter(
    "ml_rate_limit_decisions_total",
    "Rate limit decisions by scope/outcome/endpoint/backend",
    ["scope", "outcome", "endpoint", "backend"],
)

KEY_USAGE_COUNTER = Counter(
    "ml_api_key_usage_total",
    "API key usage by role and endpoint",
    ["role", "endpoint"],
)

KEY_USAGE_BY_KEY_COUNTER = Counter(
    "ml_api_key_usage_by_key_total",
    "API key usage by key id and endpoint",
    ["key_id", "endpoint"],
)


class LocalRateLimiter:
    """
    Simple in-memory token bucket keyed by API key ID.
    Suitable for single-process dev usage.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._state: Dict[int, Dict[str, float]] = {}

    def allow(self, key_id: int, rate_limit_per_sec: int) -> bool:
        now = time.time()
        capacity = float(rate_limit_per_sec)
        refill_rate = capacity  # tokens per second equal to limit

        with self._lock:
            bucket = self._state.get(key_id, {"tokens": capacity, "last": now})
            elapsed = now - bucket["last"]
            bucket["tokens"] = min(capacity, bucket["tokens"] + elapsed * refill_rate)
            if bucket["tokens"] < 1.0:
                self._state[key_id] = {"tokens": bucket["tokens"], "last": now}
                return False
            bucket["tokens"] -= 1.0
            bucket["last"] = now
            self._state[key_id] = bucket
            return True

    def allow_ip(self, ip: str, rate_limit_per_sec: float, endpoint: str = "") -> bool:
        # local IP limiter treated same as global limiter (not implemented for in-memory)
        return True

    def allow_global(self, rate_limit_per_sec: float, endpoint: str = "") -> bool:
        return True


class RedisRateLimiter:
    """
    Redis-backed token bucket with circuit-breaker.
    Keys include API key ID and endpoint for optional per-endpoint limits.
    """

    def __init__(self, client):
        self.client = client
        self._fail_count = 0
        self._tripped_until = 0.0

    def _circuit_open(self) -> bool:
        return time.time() < self._tripped_until

    def _record_failure(self):
        self._fail_count += 1
        if self._fail_count >= 3:
            self._tripped_until = time.time() + 30  # 30s open
            logger.warning("[rate-limit] Circuit open for Redis backend (30s).")

    def _record_success(self):
        self._fail_count = 0
        self._tripped_until = 0.0

    def allow(
        self,
        key_id: int,
        rate_limit_per_sec: int,
        endpoint: str = "",
        ip: str | None = None,
    ) -> bool:
        if self._circuit_open():
            return True

        key = f"rl:{key_id}:{endpoint or 'global'}"
        capacity = float(rate_limit_per_sec)
        refill_rate = capacity  # per second
        now = time.time()
        try:
            # lua script for token bucket
            # redis hell...
            script = """
            local key = KEYS[1]
            local capacity = tonumber(ARGV[1])
            local refill = tonumber(ARGV[2])
            local now = tonumber(ARGV[3])
            local ttl = tonumber(ARGV[4])
            local state = redis.call('HMGET', key, 'tokens', 'timestamp')
            local tokens = tonumber(state[1]) or capacity
            local last = tonumber(state[2]) or now
            local delta = math.max(0, now - last)
            tokens = math.min(capacity, tokens + delta * refill)
            local allowed = 0
            if tokens >= 1 then
              tokens = tokens - 1
              allowed = 1
            end
            redis.call('HMSET', key, 'tokens', tokens, 'timestamp', now)
            redis.call('EXPIRE', key, ttl)
            return allowed
            """
            ttl = max(1, int(capacity))  # ensure bucket persists briefly
            allowed = self.client.eval(script, 1, key, capacity, refill_rate, now, ttl)
            self._record_success()
            return allowed == 1
        except Exception as e:
            logger.warning(f"[rate-limit] Redis error, allowing request: {e}")
            self._record_failure()
            return True

    def allow_ip(self, ip: str, rate_limit_per_sec: float, endpoint: str = "") -> bool:
        if self._circuit_open():
            return True
        key = f"rl:ip:{ip}:{endpoint or 'global'}"
        return self._token_bucket(key, rate_limit_per_sec)

    def allow_global(self, rate_limit_per_sec: float, endpoint: str = "") -> bool:
        if self._circuit_open():
            return True
        key = f"rl:global:{endpoint or 'global'}"
        return self._token_bucket(key, rate_limit_per_sec)

    def _token_bucket(self, key: str, rate_limit_per_sec: float) -> bool:
        capacity = float(rate_limit_per_sec)
        refill_rate = capacity
        now = time.time()
        try:
            script = """
            local key = KEYS[1]
            local capacity = tonumber(ARGV[1])
            local refill = tonumber(ARGV[2])
            local now = tonumber(ARGV[3])
            local ttl = tonumber(ARGV[4])
            local state = redis.call('HMGET', key, 'tokens', 'timestamp')
            local tokens = tonumber(state[1]) or capacity
            local last = tonumber(state[2]) or now
            local delta = math.max(0, now - last)
            tokens = math.min(capacity, tokens + delta * refill)
            local allowed = 0
            if tokens >= 1 then
              tokens = tokens - 1
              allowed = 1
            end
            redis.call('HMSET', key, 'tokens', tokens, 'timestamp', now)
            redis.call('EXPIRE', key, ttl)
            return allowed
            """
            ttl = max(1, int(capacity))
            allowed = self.client.eval(script, 1, key, capacity, refill_rate, now, ttl)
            self._record_success()
            return allowed == 1
        except Exception as e:
            logger.warning(f"[rate-limit] Redis error, allowing request: {e}")
            self._record_failure()
            return True


def build_rate_limiter():
    if BACKEND == "redis":
        try:
            import redis
        except ImportError:
            logger.warning(
                "[rate-limit] redis extra not installed; using local limiter."
            )
            return LocalRateLimiter()
        try:
            client = redis.Redis.from_url(
                REDIS_URL,
                socket_timeout=1,
                socket_connect_timeout=1,
                ssl=REDIS_USE_SSL,
                ssl_certfile=REDIS_SSL_CERTFILE,
                ssl_keyfile=REDIS_SSL_KEYFILE,
                ssl_ca_certs=REDIS_SSL_CA,
            )
            client.ping()
            logger.info(f"[rate-limit] Using Redis backend at {REDIS_URL}")
            return RedisRateLimiter(client)
        except Exception as e:
            logger.warning(
                f"[rate-limit] Cannot connect to Redis ({e}); using local limiter."
            )
            return LocalRateLimiter()
    return LocalRateLimiter()


rate_limiter = build_rate_limiter()
rate_limiter.backend = BACKEND
