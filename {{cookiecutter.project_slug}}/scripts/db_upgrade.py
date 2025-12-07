import os
import sys
from alembic.config import Config
from alembic import command


def main():
    ini_path = os.path.join(os.path.dirname(__file__), "..", "alembic.ini")
    cfg = Config(ini_path)
    cfg.set_main_option("sqlalchemy.url", os.getenv("AUTH_DB_URL", ""))
    command.upgrade(cfg, "head")


if __name__ == "__main__":
    sys.exit(main())
