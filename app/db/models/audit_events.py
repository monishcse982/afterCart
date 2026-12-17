from tortoise import fields
from tortoise.models import Model


class AuditEvent(Model):
    id = fields.UUIDField(pk=True)
    customer = fields.ForeignKeyField(
        "models.Customer",
        related_name="audit_events",
        on_delete=fields.RESTRICT,
        null=True,
    )
    order = fields.ForeignKeyField(
        "models.Order",
        related_name="audit_events",
        on_delete=fields.RESTRICT,
        null=True,
    )
    preview = fields.ForeignKeyField(
        "models.ActionPreview",
        related_name="audit_events",
        on_delete=fields.RESTRICT,
        null=True,
    )
    action_request = fields.ForeignKeyField(
        "models.ActionRequest",
        related_name="audit_events",
        on_delete=fields.RESTRICT,
        null=True,
    )
    event_type = fields.CharField(max_length=60)
    request_id = fields.CharField(max_length=100, null=True, db_index=True)
    occurred_at = fields.DatetimeField()
    details = fields.JSONField(null=True)
    is_deleted = fields.BooleanField(default=False, db_default=False)

    class Meta:
        table = "audit_events"
        app = "models"
        indexes = (("order_id", "occurred_at"),)
