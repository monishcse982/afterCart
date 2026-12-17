from datetime import date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_validator

from app.db.models.order_items import OrderItemStatus
from app.db.models.orders import OrderStatus


class OrderSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    status: OrderStatus
    version: int
    created_at: datetime
    updated_at: datetime


class OrderItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    sku: str
    name: str
    quantity: int
    status: OrderItemStatus
    delivered_on: date | None
    version: int


class OrderDetail(OrderSummary):
    items: list[OrderItemResponse]


class ShipmentEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    order_id: UUID
    item_id: UUID | None
    event_type: str
    occurred_at: datetime
    details: Any | None

    @field_validator("details", mode="before")
    @classmethod
    def public_details(cls, value: Any) -> dict[str, str] | None:
        if not isinstance(value, dict):
            return None
        allowed = {"carrier", "tracking_number", "location"}
        return {
            key: detail
            for key, detail in value.items()
            if key in allowed and isinstance(detail, str) and len(detail) <= 255
        }


class OrderFacts(BaseModel):
    order: OrderDetail
    latest_shipment: ShipmentEventResponse | None
