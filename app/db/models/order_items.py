from enum import StrEnum

from tortoise import fields
from tortoise.migrations.constraints import CheckConstraint
from tortoise.models import Model
from tortoise.validators import MinValueValidator


class OrderItemStatus(StrEnum):
    PLACED = "placed"
    PROCESSING = "processing"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"


class OrderItem(Model):
    id = fields.UUIDField(pk=True)
    order = fields.ForeignKeyField(
        "models.Order",
        related_name="items",
        on_delete=fields.RESTRICT,
        db_index=True,
    )
    sku = fields.CharField(max_length=10)
    name = fields.CharField(max_length=100, null=False)
    quantity = fields.IntField(
        default=1,
        validators=[MinValueValidator(1)],
    )
    status = fields.CharEnumField(
        enum_type=OrderItemStatus,
        default=OrderItemStatus.PLACED,
        max_length=20,
    )
    delivered_on = fields.DateField(null=True)
    version = fields.IntField(
        default=1,
        validators=[MinValueValidator(1)],
    )
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)
    is_deleted = fields.BooleanField(default=False, db_default=False)

    async def save(self, *args, **kwargs):
        if self._saved_in_db:
            self.version += 1
        await super().save(*args, **kwargs)

    class Meta:
        table = "order_items"
        app = "models"
        constraints = (
            CheckConstraint(
                check=(
                    "status IN ('placed', 'processing', 'shipped', "
                    "'delivered', 'cancelled')"
                ),
                name="ck_order_items_status",
            ),
            CheckConstraint(check="quantity > 0", name="ck_order_items_quantity"),
            CheckConstraint(check="version > 0", name="ck_order_items_version"),
        )
