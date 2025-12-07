import json
import os
import time
from typing import Optional

import jwt
import requests
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2AuthorizationCodeBearer
from jwt import algorithms

OIDC_ISSUER = os.getenv("OIDC_ISSUER")
OIDC_AUDIENCE = os.getenv("OIDC_AUDIENCE")
OIDC_JWKS_URL = os.getenv("OIDC_JWKS_URL")
OIDC_INTROSPECT_URL = os.getenv("OIDC_INTROSPECT_URL")
OIDC_ALLOWED_ALGS = os.getenv("OIDC_ALLOWED_ALGS", "RS256,ES256,ES384").split(",")

oauth2_scheme = OAuth2AuthorizationCodeBearer(
    authorizationUrl=os.getenv("OIDC_AUTH_URL", "https://example.com/auth"),
    tokenUrl=os.getenv("OIDC_TOKEN_URL", "https://example.com/token"),
    auto_error=False,
)


class JWKSCache:
    def __init__(self, ttl: int = 300):
        self.ttl = ttl
        self.cached_at = 0
        self.jwks = None

    def get(self):
        now = time.time()
        if self.jwks and now - self.cached_at < self.ttl:
            return self.jwks
        if not OIDC_JWKS_URL:
            return None
        last_exc = None
        for _ in range(2):
            try:
                resp = requests.get(OIDC_JWKS_URL, timeout=5)
                resp.raise_for_status()
                self.jwks = resp.json()
                self.cached_at = now
                return self.jwks
            except Exception as exc:
                last_exc = exc
                time.sleep(1)
        raise last_exc


jwks_cache = JWKSCache()


def _get_signing_keys():
    jwks = jwks_cache.get()
    if not jwks:
        return []
    keys = []
    for key in jwks.get("keys", []):
        try:
            keys.append(algorithms.RSAAlgorithm.from_jwk(json.dumps(key)))
        except Exception:
            continue
    return keys


def validate_oidc_token(token: str):
    """
    Validates a JWT using JWKS and issuer/audience claims.
    Falls back to introspection if configured.
    """
    keys = _get_signing_keys()
    options = {"verify_aud": bool(OIDC_AUDIENCE)}
    if keys:
        for key in keys:
            try:
                return jwt.decode(
                    token,
                    key=key,
                    algorithms=OIDC_ALLOWED_ALGS,
                    audience=OIDC_AUDIENCE,
                    issuer=OIDC_ISSUER,
                    options=options,
                )
            except jwt.InvalidTokenError:
                continue

    if OIDC_INTROSPECT_URL:
        try:
            resp = requests.post(OIDC_INTROSPECT_URL, data={"token": token}, timeout=5)
            if resp.status_code == 200 and resp.json().get("active"):
                return resp.json()
        except Exception:
            pass

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid OIDC token"
    )


def require_oidc():
    async def dependency(token: Optional[str] = Depends(oauth2_scheme)):
        if not token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing OIDC token"
            )
        return validate_oidc_token(token)

    return dependency
