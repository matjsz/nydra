import os
import threading
from alembic.config import Config
from alembic import command

_lock = threading.Lock()


def run_migrations_if_enabled():
    """
    Runs Alembic upgrade head once per process when enabled.
    """
    # alembic ini lives at repo root (two levels up from src/)
    ini_path = os.path.join(os.path.dirname(__file__), "..", "..", "..", "alembic.ini")
    cfg = Config(ini_path)
    cfg.set_main_option("sqlalchemy.url", os.getenv("AUTH_DB_URL", ""))
    with _lock:
        command.upgrade(cfg, "head")
