from uuid import UUID

from app.db.models.shipment_events import ShipmentEvent


class ShipmentRepository:
    @staticmethod
    async def get_latest_shipment(order_id: UUID) -> ShipmentEvent | None:
        return (
            await ShipmentEvent.filter(order_id=order_id, is_deleted=False)
            .order_by("-occurred_at", "-id")
            .first()
        )

    @staticmethod
    async def get_shipments(
        order_id: UUID, limit: int, offset: int
    ) -> tuple[list[ShipmentEvent], int]:
        query = ShipmentEvent.filter(order_id=order_id, is_deleted=False)
        total = await query.count()
        events = await query.order_by("occurred_at", "id").offset(offset).limit(limit)
        return events, total
