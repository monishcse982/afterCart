from tortoise import fields
from tortoise.models import Model


class ShipmentEvent(Model):
    id = fields.UUIDField(pk=True)
    order = fields.ForeignKeyField(
        "models.Order",
        related_name="shipment_events",
        on_delete=fields.RESTRICT,
    )
    item = fields.ForeignKeyField(
        "models.OrderItem",
        related_name="shipment_events",
        on_delete=fields.RESTRICT,
        null=True,
    )
    event_type = fields.CharField(max_length=40)
    occurred_at = fields.DatetimeField()
    details = fields.JSONField(null=True)
    is_deleted = fields.BooleanField(default=False, db_default=False)

    class Meta:
        table = "shipment_events"
        app = "models"
        indexes = (("order_id", "occurred_at"),)
