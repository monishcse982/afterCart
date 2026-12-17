from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.schemas.common import Page
from app.api.schemas.order import OrderFacts, ShipmentEventResponse
from app.api.services.internal_auth import InternalCustomer
from app.api.services.order import OrderService
from app.db.repository.order import OrderRepository
from app.db.repository.shipment import ShipmentRepository

router = APIRouter(tags=["Internal orders"], prefix="/internal/v1/orders")


def get_internal_order_service() -> OrderService:
    return OrderService(OrderRepository(), ShipmentRepository())


OrderServiceDep = Annotated[OrderService, Depends(get_internal_order_service)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


@router.get("/{order_id}/facts", response_model=OrderFacts)
async def get_order_facts(
    service: OrderServiceDep, customer: InternalCustomer, order_id: UUID
) -> OrderFacts:
    return await service.get_order_facts(customer, order_id)


@router.get("/{order_id}/shipment-events", response_model=Page[ShipmentEventResponse])
async def get_shipment_events(
    service: OrderServiceDep,
    customer: InternalCustomer,
    order_id: UUID,
    limit: Limit = 20,
    offset: Offset = 0,
) -> Page[ShipmentEventResponse]:
    return await service.get_order_shipment_events(
        customer, order_id, limit=limit, offset=offset
    )
