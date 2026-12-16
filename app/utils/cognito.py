"""Verify Cognito access tokens before using their identity claims."""

from functools import lru_cache
from typing import Any

import jwt
from fastapi import HTTPException, status
from jwt import PyJWKClient

from app.core.config import settings
from app.core.exceptions import ApplicationError, UnauthorizedError


@lru_cache(maxsize=4)
def _jwks_client(issuer: str) -> PyJWKClient:
    return PyJWKClient(f"{issuer.rstrip('/')}/.well-known/jwks.json", timeout=5)


def verify_cognito_access_token(
    token: str, *, expected_client_id: str | None = None
) -> dict[str, Any]:
    issuer = settings.cognito_issuer
    client_id = expected_client_id or settings.cognito_client_id
    if not issuer or not client_id:
        raise ApplicationError("Cognito issuer and client ID are not configured")

    try:
        key = _jwks_client(issuer).get_signing_key_from_jwt(token).key
        claims = jwt.decode(
            token,
            key,
            algorithms=["RS256"],
            issuer=issuer,
            options={"verify_aud": False, "require": ["exp", "iss", "sub"]},
        )
    except jwt.PyJWKClientConnectionError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Token verification is temporarily unavailable",
        ) from exc
    except (jwt.InvalidTokenError, jwt.PyJWKClientError) as exc:
        raise UnauthorizedError(message="Invalid or expired token") from exc

    if claims.get("token_use") != "access" or claims.get("client_id") != client_id:
        raise UnauthorizedError(message="Invalid or expired token")

    return claims
