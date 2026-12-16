from enum import StrEnum

from tortoise import fields
from tortoise.migrations.constraints import CheckConstraint
from tortoise.models import Model


class ActionType(StrEnum):
    RETURN = "return"
    REPLACEMENT = "replacement"
    CANCELLATION = "cancellation"


class EligibilityDecision(StrEnum):
    ELIGIBLE = "eligible"
    INELIGIBLE = "ineligible"
    INDETERMINATE = "indeterminate"


class PreviewStatus(StrEnum):
    PENDING = "pending"
    REJECTED = "rejected"
    CONSUMED = "consumed"
    EXPIRED = "expired"


class ActionPreview(Model):
    id = fields.UUIDField(pk=True)
    customer = fields.ForeignKeyField(
        "models.Customer",
        related_name="action_previews",
        on_delete=fields.RESTRICT,
    )
    order = fields.ForeignKeyField(
        "models.Order",
        related_name="action_previews",
        on_delete=fields.RESTRICT,
    )
    item = fields.ForeignKeyField(
        "models.OrderItem",
        related_name="action_previews",
        on_delete=fields.RESTRICT,
        null=True,
    )
    policy_version = fields.ForeignKeyField(
        "models.PolicyVersion",
        related_name="action_previews",
        on_delete=fields.RESTRICT,
    )
    action_type = fields.CharEnumField(ActionType, max_length=20)
    decision = fields.CharEnumField(EligibilityDecision, max_length=20)
    reason_codes = fields.JSONField()
    supporting_facts = fields.JSONField()
    order_version = fields.IntField()
    item_version = fields.IntField(null=True)
    status = fields.CharEnumField(PreviewStatus, max_length=20)
    created_at = fields.DatetimeField(auto_now_add=True)
    expires_at = fields.DatetimeField()
    is_deleted = fields.BooleanField(default=False, db_default=False)

    class Meta:
        table = "action_previews"
        app = "models"
        indexes = (("customer_id", "status"),)
        constraints = (
            CheckConstraint(
                check="action_type IN ('return', 'replacement', 'cancellation')",
                name="ck_action_previews_type",
            ),
            CheckConstraint(
                check="decision IN ('eligible', 'ineligible', 'indeterminate')",
                name="ck_action_previews_decision",
            ),
            CheckConstraint(
                check="status IN ('pending', 'rejected', 'consumed', 'expired')",
                name="ck_action_previews_status",
            ),
            CheckConstraint(
                check=(
                    "(action_type = 'cancellation' AND item_id IS NULL "
                    "AND item_version IS NULL) OR "
                    "(action_type IN ('return', 'replacement') AND item_id IS NOT NULL "
                    "AND item_version IS NOT NULL)"
                ),
                name="ck_action_previews_item_scope",
            ),
            CheckConstraint(
                check="status <> 'pending' OR decision = 'eligible'",
                name="ck_action_previews_pending_eligible",
            ),
            CheckConstraint(
                check="expires_at > created_at",
                name="ck_action_previews_expiry",
            ),
        )
