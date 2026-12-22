from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.schemas.common import Page
from app.api.schemas.order import (
    OrderDetail,
    OrderFacts,
    OrderSummary,
    ShipmentEventResponse,
)
from app.api.services.auth import CurrentCustomer
from app.api.services.order import OrderService
from app.db.repository.order import OrderRepository
from app.db.repository.shipment import ShipmentRepository

router = APIRouter(tags=["Orders"], prefix="/orders")


def get_order_service() -> OrderService:
    return OrderService(OrderRepository(), ShipmentRepository())


OrderServiceDep = Annotated[OrderService, Depends(get_order_service)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


@router.get("", response_model=Page[OrderSummary])
async def get_orders(
    order_service: OrderServiceDep,
    customer: CurrentCustomer,
    limit: Limit = 20,
    offset: Offset = 0,
) -> Page[OrderSummary]:
    return await order_service.get_orders(customer, limit=limit, offset=offset)


@router.get("/{order_id}", response_model=OrderDetail)
async def get_order(
    order_service: OrderServiceDep,
    customer: CurrentCustomer,
    order_id: UUID,
) -> OrderDetail:
    return await order_service.get_order(customer, order_id)


@router.get("/{order_id}/shipment-events", response_model=Page[ShipmentEventResponse])
async def shipment_events(
    order_service: OrderServiceDep,
    customer: CurrentCustomer,
    order_id: UUID,
    limit: Limit = 20,
    offset: Offset = 0,
) -> Page[ShipmentEventResponse]:
    return await order_service.get_order_shipment_events(
        customer, order_id, limit=limit, offset=offset
    )


@router.get("/{order_id}/facts", response_model=OrderFacts)
async def get_order_facts(
    order_service: OrderServiceDep,
    customer: CurrentCustomer,
    order_id: UUID,
) -> OrderFacts:
    return await order_service.get_order_facts(customer, order_id)
