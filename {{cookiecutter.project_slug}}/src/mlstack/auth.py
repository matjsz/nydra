"""
Reusable auth utilities for API-key protected FastAPI services.
Leverages the project KeyStore implementation and security middleware.
"""

from src.api.security.key_store import KeyStore
from src.api.utils.deps import require_role
from src.api.middlewares.security import api_key_middleware_factory

__all__ = ["KeyStore", "require_role", "api_key_middleware_factory"]
