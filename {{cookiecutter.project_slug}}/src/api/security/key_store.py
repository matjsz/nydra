import os
from datetime import datetime, timedelta
from typing import Optional

from loguru import logger
from sqlalchemy import select
from sqlalchemy.orm import Session
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from src.api.security.database import SessionLocal
from src.api.security.models import ApiKey

ph = PasswordHasher()  # argon2id with sane defaults


def _prefix(raw_key: str) -> str:
    return raw_key[:12]


def _default_ttl():
    ttl_days = os.getenv("KEY_DEFAULT_TTL_DAYS")
    if ttl_days:
        try:
            return timedelta(days=int(ttl_days))
        except ValueError:
            return None
    return None


def _default_grace():
    grace_days = os.getenv("KEY_ROTATION_GRACE_DAYS")
    if grace_days:
        try:
            return timedelta(days=int(grace_days))
        except ValueError:
            return None
    return None


class KeyInfo:
    def __init__(
        self,
        id,
        name,
        role,
        rate_limit_per_sec,
        last_used_at,
        valid_from,
        expires_at,
        owner_email,
    ):
        self.id = id
        self.name = name
        self.role = role
        self.rate_limit_per_sec = rate_limit_per_sec
        self.last_used_at = last_used_at
        self.valid_from = valid_from
        self.expires_at = expires_at
        self.owner_email = owner_email


class KeyStore:
    """
    Safe API keys repository with Argon2id.
    """

    def _get_db(self) -> Session:
        return SessionLocal()

    def create_key(
        self,
        name: str,
        raw_key: str,
        role: str = "consumer",
        rate_limit_per_sec: Optional[int] = None,
        valid_from: datetime | None = None,
        expires_at: datetime | None = None,
        rotated_from: Optional[int] = None,
        owner_email: Optional[str] = None,
    ) -> int:
        """
        Creates a safe key using Argon2id.
        """
        db = self._get_db()
        try:
            key_hash = ph.hash(raw_key)
            if expires_at is None:
                ttl = _default_ttl()
                if ttl:
                    expires_at = datetime.utcnow() + ttl

            api_key = ApiKey(
                name=name,
                key_prefix=_prefix(raw_key),
                key_hash=key_hash,
                role=role,
                is_active=True,
                rate_limit_per_sec=rate_limit_per_sec,
                valid_from=valid_from,
                expires_at=expires_at,
                rotated_from=rotated_from,
                owner_email=owner_email,
            )

            db.add(api_key)
            db.commit()
            db.refresh(api_key)
            logger.info(
                "[api-keys] created",
                extra={
                    "key_id": api_key.id,
                    "name": name,
                    "role": role,
                    "owner_email": owner_email,
                    "expires_at": expires_at.isoformat() if expires_at else None,
                },
            )
            return api_key.id

        finally:
            db.close()

    def ensure_bootstrap_admin(self, name: str, raw_key: str) -> Optional[int]:
        """
        Creates a default admin key when no active admin exists.
        Returns the key id if created, otherwise None.
        """
        db = self._get_db()
        try:
            exists = (
                db.query(ApiKey)
                .filter(ApiKey.role == "admin", ApiKey.is_active.is_(True))
                .first()
            )
            if exists:
                return None
        finally:
            db.close()

        return self.create_key(name=name, raw_key=raw_key, role="admin")

    def validate_key(self, raw_key: str) -> Optional[KeyInfo]:
        """
        Validates using Argon2id.
        """
        db = self._get_db()
        try:
            stmt = select(ApiKey).where(
                ApiKey.is_active.is_(True),
                ApiKey.key_prefix == _prefix(raw_key),
            )
            candidate = db.execute(stmt).scalars().first()

            if candidate:
                try:
                    if ph.verify(candidate.key_hash, raw_key):
                        return KeyInfo(
                            id=candidate.id,
                            name=candidate.name,
                            role=candidate.role,
                            rate_limit_per_sec=candidate.rate_limit_per_sec,
                            last_used_at=candidate.last_used_at.timestamp()
                            if candidate.last_used_at
                            else None,
                            valid_from=candidate.valid_from.timestamp()
                            if candidate.valid_from
                            else None,
                            expires_at=candidate.expires_at.timestamp()
                            if candidate.expires_at
                            else None,
                            owner_email=candidate.owner_email,
                        )
                except VerifyMismatchError:
                    pass

            return None

        finally:
            db.close()

    def update_last_used(self, key_id: int):
        db = self._get_db()
        try:
            obj = db.query(ApiKey).filter(ApiKey.id == key_id).first()
            if obj:
                obj.last_used_at = datetime.utcnow()
                db.commit()
        finally:
            db.close()

    def deactivate_key(self, key_id: int):
        db = self._get_db()
        try:
            obj = db.query(ApiKey).filter(ApiKey.id == key_id).first()
            if obj:
                obj.is_active = False
                db.commit()
                logger.info("[api-keys] deactivated", extra={"key_id": key_id})
        finally:
            db.close()

    def list_keys(self):
        db = self._get_db()
        try:
            keys = db.query(ApiKey).all()
            logger.info("[api-keys] listed {count} keys", count=len(keys))
            return keys
        finally:
            db.close()

    def rotate_key(
        self,
        key_id: int,
        new_raw_key: str,
        expires_in_days: int | None = None,
        grace_days: Optional[int] = None,
    ) -> int:
        """
        Rotates a key: creates a new key linked to the old one, optionally expiring the old key.
        Returns the new key id.
        """
        db = self._get_db()
        try:
            old = (
                db.query(ApiKey)
                .filter(ApiKey.id == key_id, ApiKey.is_active.is_(True))
                .first()
            )
            if not old:
                raise ValueError("Key not found or inactive")

            valid_from = datetime.utcnow()
            expires_at = None
            if expires_in_days:
                expires_at = datetime.utcnow() + timedelta(days=expires_in_days)
            elif old.expires_at:
                expires_at = old.expires_at
            elif _default_ttl():
                expires_at = datetime.utcnow() + _default_ttl()

            new_id = self.create_key(
                name=f"{old.name}-rotated",
                raw_key=new_raw_key,
                role=old.role,
                rate_limit_per_sec=old.rate_limit_per_sec,
                valid_from=valid_from,
                rotated_from=old.id,
                expires_at=expires_at,
                owner_email=old.owner_email,
            )

            grace_delta = timedelta(days=grace_days) if grace_days else _default_grace()
            if grace_delta:
                old.expires_at = datetime.utcnow() + grace_delta
            else:
                old.is_active = False
                old.expires_at = datetime.utcnow()
            db.commit()
            logger.info(
                "[api-keys] rotated",
                extra={
                    "old_key_id": key_id,
                    "new_key_id": new_id,
                    "old_expires_at": old.expires_at.isoformat()
                    if old.expires_at
                    else None,
                    "new_expires_at": expires_at.isoformat() if expires_at else None,
                    "grace_days": grace_days,
                },
            )
            return new_id
        finally:
            db.close()
