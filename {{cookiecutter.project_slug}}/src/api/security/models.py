from datetime import datetime
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Integer,
    String,
)
from src.api.security.database import Base


class ApiKey(Base):
    __tablename__ = "api_keys"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    owner_email = Column(String, nullable=True)
    key_prefix = Column(String, nullable=False, index=True)
    key_hash = Column(String, nullable=False)
    role = Column(String, nullable=False, default="consumer")  # consumer/tester/admin
    is_active = Column(Boolean, nullable=False, default=True)
    rate_limit_per_sec = Column(Integer, nullable=True)

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    last_used_at = Column(DateTime, nullable=True)
    valid_from = Column(DateTime, nullable=True)
    expires_at = Column(DateTime, nullable=True)
    rotated_from = Column(Integer, nullable=True)
