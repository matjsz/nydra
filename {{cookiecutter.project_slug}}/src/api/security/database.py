import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base
from dotenv import load_dotenv

load_dotenv()

AUTH_DB_URL = os.getenv(
    "AUTH_DB_URL",
    "postgresql+psycopg2://admin:admin123@auth-db:5432/auth",
)

is_sqlite = AUTH_DB_URL.startswith("sqlite")

db_ssl_mode = os.getenv("DB_SSL_MODE")
db_ssl_root_cert = os.getenv("DB_SSL_ROOT_CERT")

connect_args = {"check_same_thread": False} if is_sqlite else {}
if db_ssl_mode and not is_sqlite:
    connect_args["sslmode"] = db_ssl_mode
    if db_ssl_root_cert:
        connect_args["sslrootcert"] = db_ssl_root_cert

engine = create_engine(
    AUTH_DB_URL,
    connect_args=connect_args,
    pool_pre_ping=True,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()
