from enum import StrEnum

from tortoise import fields
from tortoise.models import Model


class IngestionStatus(StrEnum):
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class IngestionRun(Model):
    id = fields.UUIDField(pk=True)
    manifest_hash = fields.CharField(max_length=64)
    image_version = fields.CharField(max_length=128, null=True)
    status = fields.CharEnumField(IngestionStatus, max_length=20)
    started_at = fields.DatetimeField(auto_now_add=True)
    finished_at = fields.DatetimeField(null=True)
    inserted_count = fields.IntField(default=0)
    unchanged_count = fields.IntField(default=0)
    published_version_ids = fields.JSONField(default=list)
    error_code = fields.CharField(max_length=80, null=True)

    class Meta:
        table = "ingestion_runs"
        app = "models"
