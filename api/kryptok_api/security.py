from dataclasses import dataclass
from functools import lru_cache

import jwt
from fastapi import Header, HTTPException, status
from jwt import PyJWKClient, PyJWTError

from .config import get_settings


@dataclass(frozen=True)
class Principal:
    sub: str
    username: str | None = None
    email: str | None = None

    @property
    def identifiers(self) -> set[str]:
        values = {self.sub}
        if self.username:
            values.add(self.username)
        if self.email:
            values.add(self.email)
        return values


@lru_cache
def _jwk_client() -> PyJWKClient | None:
    settings = get_settings()
    if not settings.keycloak_jwks_url:
        return None
    return PyJWKClient(settings.keycloak_jwks_url)


def _decode_token(token: str) -> dict:
    settings = get_settings()
    if settings.allow_dev_auth and token.startswith("dev:"):
        subject = token.removeprefix("dev:")
        return {"sub": subject, "preferred_username": subject, "email": f"{subject}@dev.local"}
    client = _jwk_client()
    if client is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="JWT validation is not configured")
    try:
        signing_key = client.get_signing_key_from_jwt(token)
        kwargs = {
            "algorithms": ["RS256"],
            "issuer": settings.keycloak_issuer,
            "options": {"verify_aud": bool(settings.keycloak_audience)},
        }
        if settings.keycloak_audience:
            kwargs["audience"] = settings.keycloak_audience
        return jwt.decode(token, signing_key.key, **kwargs)
    except PyJWTError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid JWT") from exc


def principal_from_claims(claims: dict) -> Principal:
    subject = claims.get("sub")
    if not subject:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="JWT is missing sub")
    return Principal(
        sub=subject,
        username=claims.get("preferred_username"),
        email=claims.get("email"),
    )


async def optional_principal(authorization: str | None = Header(default=None)) -> Principal | None:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid Authorization header")
    return principal_from_claims(_decode_token(token))


async def required_principal(authorization: str | None = Header(default=None)) -> Principal:
    principal = await optional_principal(authorization)
    if principal is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    return principal

