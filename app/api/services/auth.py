"""FastAPI dependency for resolving the authenticated customer."""

from typing import Annotated

from fastapi import Depends, HTTPException, status
from starlette.concurrency import run_in_threadpool

from app.api.services.customer import CustomerService
from app.db.models.customers import Customer
from app.db.repository.customer import CustomerRepository
from app.utils.api_utils import extract_bearer_token
from app.utils.cognito import verify_cognito_access_token


def get_customer_service() -> CustomerService:
    return CustomerService(CustomerRepository())


async def get_authenticated_customer(
    token: Annotated[str, Depends(extract_bearer_token)],
    customer_service: Annotated[CustomerService, Depends(get_customer_service)],
) -> Customer:
    claims = await run_in_threadpool(verify_cognito_access_token, token)
    customer = await customer_service.get_or_create(
        issuer=claims["iss"],
        subject=claims["sub"],
    )
    if customer.is_deleted:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Customer account is unavailable",
        )
    return customer


CurrentCustomer = Annotated[Customer, Depends(get_authenticated_customer)]
