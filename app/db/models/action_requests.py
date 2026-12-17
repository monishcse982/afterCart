from enum import StrEnum

from tortoise import fields
from tortoise.migrations.constraints import CheckConstraint, UniqueConstraint
from tortoise.models import Model

from app.db.models.action_previews import ActionType


class ActionRequestStatus(StrEnum):
    PENDING = "pending"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    UNKNOWN = "unknown"


class ActionRequest(Model):
    id = fields.UUIDField(pk=True)
    preview = fields.OneToOneField(
        "models.ActionPreview",
        related_name="action_request",
        on_delete=fields.RESTRICT,
    )
    customer = fields.ForeignKeyField(
        "models.Customer",
        related_name="action_requests",
        on_delete=fields.RESTRICT,
    )
    order = fields.ForeignKeyField(
        "models.Order",
        related_name="action_requests",
        on_delete=fields.RESTRICT,
    )
    item = fields.ForeignKeyField(
        "models.OrderItem",
        related_name="action_requests",
        on_delete=fields.RESTRICT,
        null=True,
    )
    action_type = fields.CharEnumField(ActionType, max_length=20)
    status = fields.CharEnumField(ActionRequestStatus, max_length=20)
    idempotency_key = fields.CharField(max_length=128)
    confirmed_at = fields.DatetimeField()
    completed_at = fields.DatetimeField(null=True)
    is_deleted = fields.BooleanField(default=False, db_default=False)

    class Meta:
        table = "action_requests"
        app = "models"
        constraints = (
            UniqueConstraint(
                fields=("customer", "idempotency_key"),
                name="uq_action_requests_customer_idempotency_key",
            ),
            CheckConstraint(
                check="action_type IN ('return', 'replacement', 'cancellation')",
                name="ck_action_requests_type",
            ),
            CheckConstraint(
                check="status IN ('pending', 'succeeded', 'failed', 'unknown')",
                name="ck_action_requests_status",
            ),
            UniqueConstraint(
                fields=("item", "action_type"),
                name="uq_action_requests_open_item_action",
                condition=(
                    "action_type IN ('return', 'replacement') "
                    "AND status IN ('pending', 'succeeded', 'unknown')"
                ),
            ),
            UniqueConstraint(
                fields=("order", "action_type"),
                name="uq_action_requests_open_cancellation",
                condition=(
                    "action_type = 'cancellation' "
                    "AND status IN ('pending', 'succeeded', 'unknown')"
                ),
            ),
            CheckConstraint(
                check=(
                    "(action_type = 'cancellation' AND item_id IS NULL) OR "
                    "(action_type IN ('return', 'replacement') AND item_id IS NOT NULL)"
                ),
                name="ck_action_requests_item_scope",
            ),
        )
