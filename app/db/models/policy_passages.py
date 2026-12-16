from tortoise import fields
from tortoise.migrations.constraints import CheckConstraint, UniqueConstraint
from tortoise.models import Model


class PolicyPassage(Model):
    id = fields.UUIDField(pk=True)
    policy_document = fields.ForeignKeyField(
        "models.PolicyDocument", related_name="passages", on_delete=fields.RESTRICT
    )
    ordinal = fields.IntField()
    heading_path = fields.JSONField()
    block_type = fields.CharField(max_length=30)
    text = fields.TextField()
    content_hash = fields.CharField(max_length=64)
    start_line = fields.IntField()
    end_line = fields.IntField()
    is_deleted = fields.BooleanField(default=False, db_default=False)

    class Meta:
        table = "policy_passages"
        app = "models"
        constraints = (
            UniqueConstraint(
                fields=("policy_document_id", "ordinal"),
                name="uq_policy_passages_document_ordinal",
            ),
            CheckConstraint(
                check="ordinal >= 0 AND start_line > 0 AND end_line >= start_line",
                name="ck_policy_passages_location",
            ),
        )
