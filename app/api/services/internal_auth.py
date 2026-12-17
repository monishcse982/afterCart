"""Service authentication and short-lived customer delegation for internal reads."""

from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, Header
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.core.exceptions import (
    ApplicationError,
    ResourceNotFoundError,
    UnauthorizedError,
)
from app.db.models.customers import Customer
from app.utils.api_utils import extract_bearer_token
from app.utils.cognito import verify_cognito_access_token

_DELEGATION_ISSUER = "aftercart-api"
_DELEGATION_AUDIENCE = "aftercart-internal"
_DELEGATION_SCOPE = "orders:read"


def issue_internal_delegation(customer: Customer) -> str:
    secret = settings.internal_delegation_secret
    if secret is None or len(secret.get_secret_value()) < 32:
        raise ApplicationError("Internal delegation is not configured")
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "iss": _DELEGATION_ISSUER,
            "aud": _DELEGATION_AUDIENCE,
            "sub": str(customer.id),
            "scope": _DELEGATION_SCOPE,
            "iat": now,
            "exp": now + timedelta(seconds=60),
        },
        secret.get_secret_value(),
        algorithm="HS256",
    )


async def get_internal_customer(
    service_token: Annotated[str, Depends(extract_bearer_token)],
    delegation: Annotated[str | None, Header(alias="X-Aftercart-Delegation")] = None,
) -> Customer:
    client_id = settings.cognito_internal_client_id
    secret = settings.internal_delegation_secret
    if not client_id or secret is None or len(secret.get_secret_value()) < 32:
        raise ApplicationError("Internal authentication is not configured")
    claims = await run_in_threadpool(
        verify_cognito_access_token,
        service_token,
        expected_client_id=client_id,
    )
    scopes = claims.get("scope")
    if (
        claims.get("sub") != client_id
        or not isinstance(scopes, str)
        or settings.cognito_internal_scope not in scopes.split()
    ):
        raise UnauthorizedError(message="Invalid internal service token")
    if not delegation:
        raise UnauthorizedError(message="Missing customer delegation")
    try:
        delegated = jwt.decode(
            delegation,
            secret.get_secret_value(),
            algorithms=["HS256"],
            issuer=_DELEGATION_ISSUER,
            audience=_DELEGATION_AUDIENCE,
            options={"require": ["iss", "aud", "sub", "iat", "exp"]},
        )
        customer_id = UUID(delegated["sub"])
        if delegated.get("scope") != _DELEGATION_SCOPE or not (
            isinstance(delegated["exp"], int)
            and isinstance(delegated["iat"], int)
            and 0 < delegated["exp"] - delegated["iat"] <= 60
        ):
            raise ValueError("Invalid delegation scope or lifetime")
    except (jwt.InvalidTokenError, ValueError, TypeError, KeyError) as exc:
        raise UnauthorizedError(message="Invalid customer delegation") from exc
    customer = await Customer.get_or_none(id=customer_id, is_deleted=False)
    if customer is None:
        raise ResourceNotFoundError(resource="customer", identifier=str(customer_id))
    return customer


InternalCustomer = Annotated[Customer, Depends(get_internal_customer)]
