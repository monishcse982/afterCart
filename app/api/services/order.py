from uuid import UUID

from app.api.schemas.common import Page
from app.api.schemas.order import (
    OrderDetail,
    OrderFacts,
    OrderSummary,
    ShipmentEventResponse,
)
from app.core.exceptions import ResourceNotFoundError
from app.db.models import Customer
from app.db.repository.order import OrderRepository
from app.db.repository.shipment import ShipmentRepository


class OrderService:
    def __init__(
        self, order_repository: OrderRepository, shipment_repository: ShipmentRepository
    ) -> None:
        self.order_repository = order_repository
        self.shipment_repository = shipment_repository

    async def get_orders(
        self, customer: Customer, limit: int, offset: int
    ) -> Page[OrderSummary]:
        orders, total = await self.order_repository.get_orders(
            customer_id=customer.id, limit=limit, offset=offset
        )
        return Page[OrderSummary](
            items=[OrderSummary.model_validate(order) for order in orders],
            total=total,
            limit=limit,
            offset=offset,
            has_more=offset + len(orders) < total,
        )

    async def get_order(self, customer: Customer, order_id: UUID) -> OrderDetail:
        order = await self.order_repository.get_order(
            customer_id=customer.id, order_id=order_id
        )
        if order is None:
            raise ResourceNotFoundError(resource="order", identifier=str(order_id))
        items = await self.order_repository.get_items(order.id)
        return OrderDetail.model_validate(
            {**OrderSummary.model_validate(order).model_dump(), "items": items}
        )

    async def get_order_shipment_events(
        self, customer: Customer, order_id: UUID, limit: int, offset: int
    ) -> Page[ShipmentEventResponse]:
        order = await self.order_repository.get_order(
            customer_id=customer.id, order_id=order_id
        )
        if order is None:
            raise ResourceNotFoundError(resource="order", identifier=str(order_id))
        events, total = await self.shipment_repository.get_shipments(
            order_id=order_id, limit=limit, offset=offset
        )
        return Page[ShipmentEventResponse](
            items=[ShipmentEventResponse.model_validate(event) for event in events],
            total=total,
            limit=limit,
            offset=offset,
            has_more=offset + len(events) < total,
        )

    async def get_order_facts(self, customer: Customer, order_id: UUID) -> OrderFacts:
        order = await self.get_order(customer, order_id)
        latest = await self.shipment_repository.get_latest_shipment(order_id)
        return OrderFacts(
            order=order,
            latest_shipment=ShipmentEventResponse.model_validate(latest)
            if latest is not None
            else None,
        )
