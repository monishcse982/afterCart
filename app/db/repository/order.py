from uuid import UUID

from app.db.models.order_items import OrderItem
from app.db.models.orders import Order


class OrderRepository:
    @staticmethod
    async def get_order(customer_id: UUID, order_id: UUID) -> Order | None:
        return await Order.get_or_none(
            customer_id=customer_id, id=order_id, is_deleted=False
        )

    @staticmethod
    async def get_orders(
        customer_id: UUID, limit: int, offset: int
    ) -> tuple[list[Order], int]:
        base_query = Order.filter(customer_id=customer_id, is_deleted=False)
        total = await base_query.count()
        items = (
            await base_query.order_by("-created_at", "-id").offset(offset).limit(limit)
        )
        return items, total

    @staticmethod
    async def get_items(order_id: UUID) -> list[OrderItem]:
        return await OrderItem.filter(order_id=order_id, is_deleted=False).order_by(
            "created_at", "id"
        )

    @staticmethod
    async def get_item(order_id: UUID, item_id: UUID) -> OrderItem | None:
        return await OrderItem.get_or_none(
            id=item_id, order_id=order_id, is_deleted=False
        )
