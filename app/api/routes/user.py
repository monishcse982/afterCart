from fastapi import APIRouter

from app.api.schemas.customer import CustomerResponse
from app.api.services.auth import CurrentCustomer

router = APIRouter(tags=["Customer"])


@router.get("/me", response_model=CustomerResponse)
async def me(customer: CurrentCustomer) -> CustomerResponse:
    return CustomerResponse.model_validate(customer)
