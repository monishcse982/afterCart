from typing import TYPE_CHECKING

from tortoise import fields
from tortoise.fields import ReverseRelation
from tortoise.migrations.constraints import UniqueConstraint
from tortoise.models import Model

if TYPE_CHECKING:
    from app.db.models.orders import Order


class Customer(Model):
    id = fields.UUIDField(pk=True)
    auth_issuer = fields.CharField(max_length=255)
    auth_subject = fields.CharField(max_length=255)
    display_name = fields.CharField(max_length=160, null=True)
    created_at = fields.DatetimeField(auto_now_add=True)
    is_deleted = fields.BooleanField(default=False, db_default=False)
    orders: ReverseRelation["Order"]

    class Meta:
        table = "customers"
        app = "models"
        constraints = (
            UniqueConstraint(
                fields=("auth_subject", "auth_issuer"), name="unique_auth_subject"
            ),
        )
