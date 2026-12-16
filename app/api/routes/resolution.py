from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Response, status

from app.api.schemas.common import Page
from app.api.schemas.resolution import (
    ActionRequestResponse,
    DecisionResponse,
    PreviewRequest,
    PreviewResponse,
)
from app.api.services.auth import CurrentCustomer
from app.api.services.resolution import ResolutionService
from app.db.repository.order import OrderRepository
from app.db.repository.policy import PolicyRepository
from app.db.repository.resolution import ResolutionRepository

router = APIRouter(tags=["Resolutions"])


def get_resolution_service() -> ResolutionService:
    return ResolutionService(
        OrderRepository(), ResolutionRepository(), PolicyRepository()
    )


ResolutionServiceDep = Annotated[ResolutionService, Depends(get_resolution_service)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


@router.get(
    "/orders/{order_id}/action-requests", response_model=Page[ActionRequestResponse]
)
async def get_order_action_requests(
    service: ResolutionServiceDep,
    customer: CurrentCustomer,
    order_id: UUID,
    limit: Limit = 20,
    offset: Offset = 0,
) -> Page[ActionRequestResponse]:
    return await service.get_order_action_requests(customer, order_id, limit, offset)


@router.get("/action-requests/{request_id}", response_model=ActionRequestResponse)
async def get_action_request(
    service: ResolutionServiceDep,
    customer: CurrentCustomer,
    request_id: UUID,
) -> ActionRequestResponse:
    return await service.get_action_request(customer, request_id)


@router.post("/orders/{order_id}/previews", response_model=DecisionResponse)
async def create_preview(
    service: ResolutionServiceDep,
    customer: CurrentCustomer,
    order_id: UUID,
    request: PreviewRequest,
) -> DecisionResponse:
    return await service.create_preview(customer, order_id, request)


@router.get("/previews/{preview_id}", response_model=PreviewResponse)
async def get_preview(
    service: ResolutionServiceDep,
    customer: CurrentCustomer,
    preview_id: UUID,
) -> PreviewResponse:
    return await service.get_preview(customer, preview_id)


@router.post(
    "/previews/{preview_id}/confirm",
    response_model=ActionRequestResponse,
    status_code=status.HTTP_201_CREATED,
)
async def confirm_preview(
    service: ResolutionServiceDep,
    customer: CurrentCustomer,
    preview_id: UUID,
    response: Response,
    idempotency_key: Annotated[
        str,
        Header(
            alias="Idempotency-Key",
            min_length=1,
            max_length=128,
            pattern=r"^[!-~]+$",
        ),
    ],
) -> ActionRequestResponse:
    result, created = await service.confirm_preview(
        customer, preview_id, idempotency_key
    )
    if not created:
        response.status_code = status.HTTP_200_OK
    return result


@router.post("/previews/{preview_id}/reject", response_model=PreviewResponse)
async def reject_preview(
    service: ResolutionServiceDep,
    customer: CurrentCustomer,
    preview_id: UUID,
) -> PreviewResponse:
    return await service.reject_preview(customer, preview_id)
