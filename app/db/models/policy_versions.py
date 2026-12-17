from enum import StrEnum

from tortoise import fields
from tortoise.migrations.constraints import CheckConstraint, UniqueConstraint
from tortoise.models import Model


class PolicyType(StrEnum):
    RETURN = "return"
    DAMAGED_ITEM = "damaged_item"
    CANCELLATION = "cancellation"


class PolicyVersion(Model):
    id = fields.UUIDField(pk=True)
    policy_type = fields.CharEnumField(PolicyType, max_length=30)
    version = fields.CharField(max_length=50)
    rule_config = fields.JSONField()
    effective_from = fields.DatetimeField()
    effective_until = fields.DatetimeField(null=True)
    is_published = fields.BooleanField(default=False, db_default=False)
    is_deleted = fields.BooleanField(default=False, db_default=False)

    class Meta:
        table = "policy_versions"
        app = "models"
        constraints = (
            UniqueConstraint(
                fields=("policy_type", "version"),
                name="uq_policy_versions_type_version",
            ),
            CheckConstraint(
                check="policy_type IN ('return', 'damaged_item', 'cancellation')",
                name="ck_policy_versions_type",
            ),
            CheckConstraint(
                check="effective_until IS NULL OR effective_until > effective_from",
                name="ck_policy_versions_effective_range",
            ),
        )
