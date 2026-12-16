from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.schemas.policy import PolicyResponse
from app.api.services.auth import CurrentCustomer
from app.api.services.policy import PolicyService
from app.db.models.policy_versions import PolicyType
from app.db.repository.policy import PolicyRepository

router = APIRouter(tags=["Policies"], prefix="/policies")


def get_policy_service() -> PolicyService:
    return PolicyService(PolicyRepository())


PolicyServiceDep = Annotated[PolicyService, Depends(get_policy_service)]


@router.get("/{policy_type}/current", response_model=PolicyResponse)
async def get_current_policy(
    service: PolicyServiceDep,
    customer: CurrentCustomer,
    policy_type: PolicyType,
) -> PolicyResponse:
    return await service.get_current(policy_type)
