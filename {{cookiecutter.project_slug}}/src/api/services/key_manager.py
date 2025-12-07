import os
import random
import socket
import threading
import uuid
from datetime import datetime
from typing import Set, Tuple

from loguru import logger
from prometheus_client import Counter, Gauge
from dotenv import load_dotenv

from src.api.security.key_store import KeyStore
from src.api.utils.emailer import send_email

try:
    import redis  # type: ignore
except Exception:  # pragma: no cover - optional dep
    redis = None


load_dotenv()

KEY_MANAGER_ENABLED = os.getenv("ENABLE_KEY_MANAGER", "true").lower() == "true"
KEY_MANAGER_INTERVAL_SECONDS = int(os.getenv("KEY_MANAGER_INTERVAL_SECONDS", "300"))
KEY_MANAGER_NOTIFY_OWNER = (
    os.getenv("KEY_MANAGER_NOTIFY_OWNER", "true").lower() == "true"
)
KEY_MANAGER_USE_REDIS_LOCK = (
    os.getenv("KEY_MANAGER_USE_REDIS_LOCK", "false").lower() == "true"
)
KEY_NOTIFY_DAYS = int(os.getenv("KEY_NOTIFY_DAYS", "7"))

REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
REDIS_USE_SSL = os.getenv("REDIS_USE_SSL", "false").lower() == "true"
REDIS_SSL_CERTFILE = os.getenv("REDIS_SSL_CERTFILE")
REDIS_SSL_KEYFILE = os.getenv("REDIS_SSL_KEYFILE")
REDIS_SSL_CA = os.getenv("REDIS_SSL_CA")

API_KEYS_TOTAL = Gauge(
    "ml_api_keys_total",
    "Total API keys by role and active flag",
    ["role", "is_active"],
)
API_KEYS_EXPIRING = Gauge(
    "ml_api_keys_expiring_soon_total",
    "Count of keys expiring within notify window",
)
API_KEYS_EXPIRED = Gauge(
    "ml_api_keys_expired_total",
    "Count of expired keys still marked active",
)
API_KEY_NOTIFICATIONS = Counter(
    "ml_api_key_expiry_notifications_total",
    "Notifications sent for expiring keys",
)


class KeyManager:
    """
    Lightweight in-process key monitor. Periodically scans keys, logs/alerts on
    expiry, and can send email notifications without requiring a scheduler.
    """

    def __init__(self):
        self.ks = KeyStore()
        self.interval = KEY_MANAGER_INTERVAL_SECONDS
        self.notify_days = KEY_NOTIFY_DAYS
        self.notify_owner = KEY_MANAGER_NOTIFY_OWNER
        self._lock_token = f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex}"
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        # remember (key_id, expires_at_ts) to avoid repeat emails unless expiry changes
        self._notified: Set[Tuple[int, float]] = set()
        self._redis_client = (
            self._build_redis_lock_client() if KEY_MANAGER_USE_REDIS_LOCK else None
        )
        self._redis_lock_key = "keymgr:lock"
        self._lock_ttl = self.interval + 10

    def _build_redis_lock_client(self):
        if not redis:
            logger.warning(
                "[key-manager] Redis lock requested but redis extra not installed."
            )
            return None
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
            return client
        except Exception as e:  # pragma: no cover - network dependent
            logger.warning(f"[key-manager] Unable to connect to Redis for lock: {e}")
            return None

    def _acquire_lock(self) -> bool:
        if not self._redis_client:
            return True
        try:
            # set NX with TTL; if already held by this instance, refresh and continue
            acquired = self._redis_client.set(
                self._redis_lock_key, self._lock_token, nx=True, ex=self._lock_ttl
            )
            if acquired:
                return True

            current = self._redis_client.get(self._redis_lock_key)
            if current and current.decode() == self._lock_token:
                self._refresh_lock()
                return True
            return False
        except Exception as e:  # pragma: no cover
            logger.warning(f"[key-manager] Redis lock error, proceeding unlocked: {e}")
            return True

    def _refresh_lock(self):
        if not self._redis_client:
            return
        try:
            script = """
            if redis.call("GET", KEYS[1]) == ARGV[1] then
              return redis.call("PEXPIRE", KEYS[1], ARGV[2])
            else
              return 0
            end
            """
            self._redis_client.eval(
                script,
                1,
                self._redis_lock_key,
                self._lock_token,
                int(self._lock_ttl * 1000),
            )
        except Exception:
            # non-fatal
            pass

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        logger.info(
            "[key-manager] starting background monitor (interval={}s)", self.interval
        )
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
        logger.info("[key-manager] stopped")

    def _run(self):
        # initial tick immediately, then sleep
        while not self._stop.is_set():
            try:
                self._tick()
            except Exception as e:  # pragma: no cover - guard rail
                logger.warning(f"[key-manager] tick error: {e}")
            jitter = random.uniform(0, min(30, self.interval * 0.1))
            self._stop.wait(self.interval + jitter)

    def _tick(self):
        # optional leader lock
        if not self._acquire_lock():
            logger.debug("[key-manager] lock held elsewhere; skipping tick.")
            return
        self._refresh_lock()

        keys = self.ks.list_keys()
        now = datetime.utcnow()
        expiring = 0
        expired = 0

        # reset gauges before recount
        API_KEYS_TOTAL.clear()

        for k in keys:
            API_KEYS_TOTAL.labels(role=k.role, is_active=str(k.is_active)).inc()
            if not k.is_active:
                continue

            if k.expires_at:
                delta = k.expires_at - now
                days_left = delta.total_seconds() / 86400
                if days_left <= 0:
                    expired += 1
                    logger.warning(
                        "[api-keys] expired key detected",
                        extra={
                            "key_id": k.id,
                            "name": k.name,
                            "owner_email": k.owner_email,
                        },
                    )
                elif days_left <= self.notify_days:
                    expiring += 1
                    logger.warning(
                        "[api-keys] key expiring soon",
                        extra={
                            "key_id": k.id,
                            "name": k.name,
                            "owner_email": k.owner_email,
                            "expires_at": k.expires_at.isoformat(),
                            "days_left": round(days_left, 2),
                        },
                    )
                    self._maybe_notify_owner(k.id, k.name, k.owner_email, k.expires_at)

        API_KEYS_EXPIRING.set(expiring)
        API_KEYS_EXPIRED.set(expired)

    def _maybe_notify_owner(
        self, key_id: int, name: str, owner_email: str | None, expires_at
    ):
        if not self.notify_owner:
            return
        if not owner_email:
            logger.debug(
                "[api-keys] no owner email; skipping notification",
                extra={"key_id": key_id},
            )
            return
        expires_ts = expires_at.timestamp()
        cache_key = (key_id, expires_ts)
        if cache_key in self._notified:
            return
        subject = (
            f"{os.getenv('PROJECT_NAME', 'ML API')} - API Key Near Expiration Date"
        )
        body = (
            f"The API key labeled as '{name}' is almost expiring on {expires_at.isoformat()}. "
            "Consider rotating or issuing a new key."
        )
        send_email(owner_email, subject, body)
        API_KEY_NOTIFICATIONS.inc()
        self._notified.add(cache_key)


key_manager = KeyManager()
