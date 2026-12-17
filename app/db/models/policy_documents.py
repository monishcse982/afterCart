from tortoise import fields
from tortoise.models import Model


class PolicyDocument(Model):
    id = fields.UUIDField(pk=True)
    policy_version = fields.ForeignKeyField(
        "models.PolicyVersion",
        related_name="documents",
        on_delete=fields.RESTRICT,
    )
    source = fields.CharField(max_length=255)
    title = fields.CharField(max_length=255)
    content = fields.TextField()
    content_hash = fields.CharField(max_length=64)
    is_deleted = fields.BooleanField(default=False, db_default=False)

    class Meta:
        table = "policy_documents"
        app = "models"
