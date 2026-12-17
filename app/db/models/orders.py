from enum import StrEnum
from typing import TYPE_CHECKING

from tortoise import fields
from tortoise.fields import ReverseRelation
from tortoise.migrations.constraints import CheckConstraint
from tortoise.models import Model
from tortoise.validators import MinValueValidator

if TYPE_CHECKING:
    from app.db.models.order_items import OrderItem


class OrderStatus(StrEnum):
    PLACED = "placed"
    PROCESSING = "processing"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"


class Order(Model):
    id = fields.UUIDField(primary_key=True)
    customer = fields.ForeignKeyField(
        "models.Customer",
        related_name="orders",
        on_delete=fields.RESTRICT,
        db_index=True,
    )
    status = fields.CharEnumField(
        enum_type=OrderStatus,
        default=OrderStatus.PLACED,
        max_length=20,
    )
    version = fields.IntField(
        default=1,
        validators=[MinValueValidator(1)],
    )
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)
    is_deleted = fields.BooleanField(default=False, db_default=False)
    items: ReverseRelation["OrderItem"]

    async def save(self, *args, **kwargs):
        if self._saved_in_db:
            self.version += 1
        await super().save(*args, **kwargs)

    class Meta:
        table = "orders"
        app = "models"
        constraints = (
            CheckConstraint(
                check=(
                    "status IN ('placed', 'processing', 'shipped', "
                    "'delivered', 'cancelled')"
                ),
                name="ck_orders_status",
            ),
            CheckConstraint(check="version > 0", name="ck_orders_version"),
        )
