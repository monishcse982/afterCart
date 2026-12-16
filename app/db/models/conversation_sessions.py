from tortoise import fields
from tortoise.models import Model


class ConversationSession(Model):
    id = fields.UUIDField(pk=True)
    customer = fields.ForeignKeyField(
        "models.Customer",
        related_name="conversation_sessions",
        on_delete=fields.RESTRICT,
    )
    order = fields.ForeignKeyField(
        "models.Order",
        related_name="conversation_sessions",
        on_delete=fields.RESTRICT,
        null=True,
    )
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)
    is_deleted = fields.BooleanField(default=False, db_default=False)

    class Meta:
        table = "conversation_sessions"
        app = "models"
