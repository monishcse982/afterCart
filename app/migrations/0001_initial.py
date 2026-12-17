import functools
from json import dumps, loads
from uuid import uuid4

from tortoise import fields, migrations
from tortoise.fields.base import OnDelete
from tortoise.indexes import Index
from tortoise.migrations import operations as ops
from tortoise.migrations.constraints import CheckConstraint, UniqueConstraint

from app.db.models.action_previews import ActionType, EligibilityDecision, PreviewStatus
from app.db.models.action_requests import ActionRequestStatus
from app.db.models.ingestion_runs import IngestionStatus
from app.db.models.order_items import OrderItemStatus
from app.db.models.orders import OrderStatus
from app.db.models.policy_versions import PolicyType


class Migration(migrations.Migration):
    initial = True

    operations = [
        ops.CreateModel(
            name="Customer",
            fields=[
                (
                    "id",
                    fields.UUIDField(
                        primary_key=True, default=uuid4, unique=True, db_index=True
                    ),
                ),
                ("auth_issuer", fields.CharField(max_length=255)),
                ("auth_subject", fields.CharField(max_length=255)),
                ("display_name", fields.CharField(null=True, max_length=160)),
                ("created_at", fields.DatetimeField(auto_now=False, auto_now_add=True)),
                ("is_deleted", fields.BooleanField(default=False, db_default=False)),
            ],
            options={
                "table": "customers",
                "app": "models",
                "constraints": [
                    UniqueConstraint(
                        fields=("auth_subject", "auth_issuer"),
                        name="unique_auth_subject",
                    )
                ],
                "pk_attr": "id",
            },
            bases=["Model"],
        ),
        ops.CreateModel(
            name="Order",
            fields=[
                (
                    "id",
                    fields.UUIDField(
                        primary_key=True, default=uuid4, unique=True, db_index=True
                    ),
                ),
                (
                    "customer",
                    fields.ForeignKeyField(
                        "models.Customer",
                        source_field="customer_id",
                        db_index=True,
                        db_constraint=True,
                        to_field="id",
                        related_name="orders",
                        on_delete=OnDelete.RESTRICT,
                    ),
                ),
                (
                    "status",
                    fields.CharEnumField(
                        default=OrderStatus.PLACED,
                        description="PLACED: placed\nPROCESSING: processing\nSHIPPED: shipped\nDELIVERED: delivered\nCANCELLED: cancelled",
                        enum_type=OrderStatus,
                        max_length=20,
                    ),
                ),
                ("version", fields.IntField(default=1)),
                ("created_at", fields.DatetimeField(auto_now=False, auto_now_add=True)),
                ("updated_at", fields.DatetimeField(auto_now=True, auto_now_add=False)),
                ("is_deleted", fields.BooleanField(default=False, db_default=False)),
            ],
            options={
                "table": "orders",
                "app": "models",
                "constraints": [
                    CheckConstraint(
                        check="status IN ('placed', 'processing', 'shipped', 'delivered', 'cancelled')",
                        name="ck_orders_status",
                    ),
                    CheckConstraint(check="version > 0", name="ck_orders_version"),
                ],
                "pk_attr": "id",
            },
            bases=["Model"],
        ),
        ops.CreateModel(
            name="ConversationSession",
            fields=[
                (
                    "id",
                    fields.UUIDField(
                        primary_key=True, default=uuid4, unique=True, db_index=True
                    ),
                ),
                (
                    "customer",
                    fields.ForeignKeyField(
                        "models.Customer",
                        source_field="customer_id",
                        db_constraint=True,
                        to_field="id",
                        related_name="conversation_sessions",
                        on_delete=OnDelete.RESTRICT,
                    ),
                ),
                (
                    "order",
                    fields.ForeignKeyField(
                        "models.Order",
                        source_field="order_id",
                        null=True,
                        db_constraint=True,
                        to_field="id",
                        related_name="conversation_sessions",
                        on_delete=OnDelete.RESTRICT,
                    ),
                ),
                ("created_at", fields.DatetimeField(auto_now=False, auto_now_add=True)),
                ("updated_at", fields.DatetimeField(auto_now=True, auto_now_add=False)),
                ("is_deleted", fields.BooleanField(default=False, db_default=False)),
            ],
            options={
                "table": "conversation_sessions",
                "app": "models",
                "pk_attr": "id",
            },
            bases=["Model"],
        ),
        ops.CreateModel(
            name="OrderItem",
            fields=[
                (
                    "id",
                    fields.UUIDField(
                        primary_key=True, default=uuid4, unique=True, db_index=True
                    ),
                ),
                (
                    "order",
                    fields.ForeignKeyField(
                        "models.Order",
                        source_field="order_id",
                        db_index=True,
                        db_constraint=True,
                        to_field="id",
                        related_name="items",
                        on_delete=OnDelete.RESTRICT,
                    ),
                ),
                ("sku", fields.CharField(max_length=10)),
                ("name", fields.CharField(max_length=100)),
                ("quantity", fields.IntField(default=1)),
                (
                    "status",
                    fields.CharEnumField(
                        default=OrderItemStatus.PLACED,
                        description="PLACED: placed\nPROCESSING: processing\nSHIPPED: shipped\nDELIVERED: delivered\nCANCELLED: cancelled",
                        enum_type=OrderItemStatus,
                        max_length=20,
                    ),
                ),
                ("delivered_on", fields.DateField(null=True)),
                ("version", fields.IntField(default=1)),
                ("created_at", fields.DatetimeField(auto_now=False, auto_now_add=True)),
                ("updated_at", fields.DatetimeField(auto_now=True, auto_now_add=False)),
                ("is_deleted", fields.BooleanField(default=False, db_default=False)),
            ],
            options={
                "table": "order_items",
                "app": "models",
                "constraints": [
                    CheckConstraint(
                        check="status IN ('placed', 'processing', 'shipped', 'delivered', 'cancelled')",
                        name="ck_order_items_status",
                    ),
                    CheckConstraint(
                        check="quantity > 0", name="ck_order_items_quantity"
                    ),
                    CheckConstraint(check="version > 0", name="ck_order_items_version"),
                ],
                "pk_attr": "id",
            },
            bases=["Model"],
        ),
        ops.CreateModel(
            name="PolicyVersion",
            fields=[
                (
                    "id",
                    fields.UUIDField(
                        primary_key=True, default=uuid4, unique=True, db_index=True
                    ),
                ),
                (
                    "policy_type",
                    fields.CharEnumField(
                        description="RETURN: return\nDAMAGED_ITEM: damaged_item\nCANCELLATION: cancellation",
                        enum_type=PolicyType,
                        max_length=30,
                    ),
                ),
                ("version", fields.CharField(max_length=50)),
                (
                    "rule_config",
                    fields.JSONField(
                        encoder=functools.partial(dumps, separators=(",", ":")),
                        decoder=loads,
                    ),
                ),
                (
                    "effective_from",
                    fields.DatetimeField(auto_now=False, auto_now_add=False),
                ),
                (
                    "effective_until",
                    fields.DatetimeField(null=True, auto_now=False, auto_now_add=False),
                ),
                ("is_published", fields.BooleanField(default=False, db_default=False)),
                ("is_deleted", fields.BooleanField(default=False, db_default=False)),
            ],
            options={
                "table": "policy_versions",
                "app": "models",
                "constraints": [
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
                ],
                "pk_attr": "id",
            },
            bases=["Model"],
        ),
        ops.CreateModel(
            name="ActionPreview",
            fields=[
                (
                    "id",
                    fields.UUIDField(
                        primary_key=True, default=uuid4, unique=True, db_index=True
                    ),
                ),
                (
                    "customer",
                    fields.ForeignKeyField(
                        "models.Customer",
                        source_field="customer_id",
                        db_constraint=True,
                        to_field="id",
                        related_name="action_previews",
                        on_delete=OnDelete.RESTRICT,
                    ),
                ),
                (
                    "order",
                    fields.ForeignKeyField(
                        "models.Order",
                        source_field="order_id",
                        db_constraint=True,
                        to_field="id",
                        related_name="action_previews",
                        on_delete=OnDelete.RESTRICT,
                    ),
                ),
                (
                    "item",
                    fields.ForeignKeyField(
                        "models.OrderItem",
                        source_field="item_id",
                        null=True,
                        db_constraint=True,
                        to_field="id",
                        related_name="action_previews",
                        on_delete=OnDelete.RESTRICT,
                    ),
                ),
                (
                    "policy_version",
                    fields.ForeignKeyField(
                        "models.PolicyVersion",
                        source_field="policy_version_id",
                        db_constraint=True,
                        to_field="id",
                        related_name="action_previews",
                        on_delete=OnDelete.RESTRICT,
                    ),
                ),
                (
                    "action_type",
                    fields.CharEnumField(
                        description="RETURN: return\nREPLACEMENT: replacement\nCANCELLATION: cancellation",
                        enum_type=ActionType,
                        max_length=20,
                    ),
                ),
                (
                    "decision",
                    fields.CharEnumField(
                        description="ELIGIBLE: eligible\nINELIGIBLE: ineligible\nINDETERMINATE: indeterminate",
                        enum_type=EligibilityDecision,
                        max_length=20,
                    ),
                ),
                (
                    "reason_codes",
                    fields.JSONField(
                        encoder=functools.partial(dumps, separators=(",", ":")),
                        decoder=loads,
                    ),
                ),
                (
                    "supporting_facts",
                    fields.JSONField(
                        encoder=functools.partial(dumps, separators=(",", ":")),
                        decoder=loads,
                    ),
                ),
                ("order_version", fields.IntField()),
                ("item_version", fields.IntField(null=True)),
                (
                    "status",
                    fields.CharEnumField(
                        description="PENDING: pending\nREJECTED: rejected\nCONSUMED: consumed\nEXPIRED: expired",
                        enum_type=PreviewStatus,
                        max_length=20,
                    ),
                ),
                ("created_at", fields.DatetimeField(auto_now=False, auto_now_add=True)),
                (
                    "expires_at",
                    fields.DatetimeField(auto_now=False, auto_now_add=False),
                ),
                ("is_deleted", fields.BooleanField(default=False, db_default=False)),
            ],
            options={
                "table": "action_previews",
                "app": "models",
                "constraints": [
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
                        check="(action_type = 'cancellation' AND item_id IS NULL AND item_version IS NULL) OR (action_type IN ('return', 'replacement') AND item_id IS NOT NULL AND item_version IS NOT NULL)",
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
                ],
                "indexes": [Index(fields=["customer_id", "status"])],
                "pk_attr": "id",
            },
            bases=["Model"],
        ),
        ops.CreateModel(
            name="ActionRequest",
            fields=[
                (
                    "id",
                    fields.UUIDField(
                        primary_key=True, default=uuid4, unique=True, db_index=True
                    ),
                ),
                (
                    "preview",
                    fields.OneToOneField(
                        "models.ActionPreview",
                        source_field="preview_id",
                        db_constraint=True,
                        to_field="id",
                        related_name="action_request",
                        on_delete=OnDelete.RESTRICT,
                    ),
                ),
                (
                    "customer",
                    fields.ForeignKeyField(
                        "models.Customer",
                        source_field="customer_id",
                        db_constraint=True,
                        to_field="id",
                        related_name="action_requests",
                        on_delete=OnDelete.RESTRICT,
                    ),
                ),
                (
                    "order",
                    fields.ForeignKeyField(
                        "models.Order",
                        source_field="order_id",
                        db_constraint=True,
                        to_field="id",
                        related_name="action_requests",
                        on_delete=OnDelete.RESTRICT,
                    ),
                ),
                (
                    "item",
                    fields.ForeignKeyField(
                        "models.OrderItem",
                        source_field="item_id",
                        null=True,
                        db_constraint=True,
                        to_field="id",
                        related_name="action_requests",
                        on_delete=OnDelete.RESTRICT,
                    ),
                ),
                (
                    "action_type",
                    fields.CharEnumField(
                        description="RETURN: return\nREPLACEMENT: replacement\nCANCELLATION: cancellation",
                        enum_type=ActionType,
                        max_length=20,
                    ),
                ),
                (
                    "status",
                    fields.CharEnumField(
                        description="PENDING: pending\nSUCCEEDED: succeeded\nFAILED: failed\nUNKNOWN: unknown",
                        enum_type=ActionRequestStatus,
                        max_length=20,
                    ),
                ),
                ("idempotency_key", fields.CharField(max_length=128)),
                (
                    "confirmed_at",
                    fields.DatetimeField(auto_now=False, auto_now_add=False),
                ),
                (
                    "completed_at",
                    fields.DatetimeField(null=True, auto_now=False, auto_now_add=False),
                ),
                ("is_deleted", fields.BooleanField(default=False, db_default=False)),
            ],
            options={
                "table": "action_requests",
                "app": "models",
                "constraints": [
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
                        condition="action_type IN ('return', 'replacement') AND status IN ('pending', 'succeeded', 'unknown')",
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
                        check="(action_type = 'cancellation' AND item_id IS NULL) OR (action_type IN ('return', 'replacement') AND item_id IS NOT NULL)",
                        name="ck_action_requests_item_scope",
                    ),
                ],
                "pk_attr": "id",
            },
            bases=["Model"],
        ),
        ops.CreateModel(
            name="AuditEvent",
            fields=[
                (
                    "id",
                    fields.UUIDField(
                        primary_key=True, default=uuid4, unique=True, db_index=True
                    ),
                ),
                (
                    "customer",
                    fields.ForeignKeyField(
                        "models.Customer",
                        source_field="customer_id",
                        null=True,
                        db_constraint=True,
                        to_field="id",
                        related_name="audit_events",
                        on_delete=OnDelete.RESTRICT,
                    ),
                ),
                (
                    "order",
                    fields.ForeignKeyField(
                        "models.Order",
                        source_field="order_id",
                        null=True,
                        db_constraint=True,
                        to_field="id",
                        related_name="audit_events",
                        on_delete=OnDelete.RESTRICT,
                    ),
                ),
                (
                    "preview",
                    fields.ForeignKeyField(
                        "models.ActionPreview",
                        source_field="preview_id",
                        null=True,
                        db_constraint=True,
                        to_field="id",
                        related_name="audit_events",
                        on_delete=OnDelete.RESTRICT,
                    ),
                ),
                (
                    "action_request",
                    fields.ForeignKeyField(
                        "models.ActionRequest",
                        source_field="action_request_id",
                        null=True,
                        db_constraint=True,
                        to_field="id",
                        related_name="audit_events",
                        on_delete=OnDelete.RESTRICT,
                    ),
                ),
                ("event_type", fields.CharField(max_length=60)),
                (
                    "request_id",
                    fields.CharField(null=True, db_index=True, max_length=100),
                ),
                (
                    "occurred_at",
                    fields.DatetimeField(auto_now=False, auto_now_add=False),
                ),
                (
                    "details",
                    fields.JSONField(
                        null=True,
                        encoder=functools.partial(dumps, separators=(",", ":")),
                        decoder=loads,
                    ),
                ),
                ("is_deleted", fields.BooleanField(default=False, db_default=False)),
            ],
            options={
                "table": "audit_events",
                "app": "models",
                "indexes": [Index(fields=["order_id", "occurred_at"])],
                "pk_attr": "id",
            },
            bases=["Model"],
        ),
        ops.CreateModel(
            name="PolicyDocument",
            fields=[
                (
                    "id",
                    fields.UUIDField(
                        primary_key=True, default=uuid4, unique=True, db_index=True
                    ),
                ),
                (
                    "policy_version",
                    fields.ForeignKeyField(
                        "models.PolicyVersion",
                        source_field="policy_version_id",
                        db_constraint=True,
                        to_field="id",
                        related_name="documents",
                        on_delete=OnDelete.RESTRICT,
                    ),
                ),
                ("source", fields.CharField(max_length=255)),
                ("title", fields.CharField(max_length=255)),
                ("content", fields.TextField(unique=False)),
                ("content_hash", fields.CharField(max_length=64)),
                ("is_deleted", fields.BooleanField(default=False, db_default=False)),
            ],
            options={"table": "policy_documents", "app": "models", "pk_attr": "id"},
            bases=["Model"],
        ),
        ops.CreateModel(
            name="IngestionRun",
            fields=[
                (
                    "id",
                    fields.UUIDField(
                        primary_key=True, default=uuid4, unique=True, db_index=True
                    ),
                ),
                ("manifest_hash", fields.CharField(max_length=64)),
                ("image_version", fields.CharField(max_length=128, null=True)),
                (
                    "status",
                    fields.CharEnumField(enum_type=IngestionStatus, max_length=20),
                ),
                ("started_at", fields.DatetimeField(auto_now=False, auto_now_add=True)),
                (
                    "finished_at",
                    fields.DatetimeField(null=True, auto_now=False, auto_now_add=False),
                ),
                ("inserted_count", fields.IntField(default=0)),
                ("unchanged_count", fields.IntField(default=0)),
                (
                    "published_version_ids",
                    fields.JSONField(
                        default=list,
                        encoder=functools.partial(dumps, separators=(",", ":")),
                        decoder=loads,
                    ),
                ),
                ("error_code", fields.CharField(max_length=80, null=True)),
            ],
            options={"table": "ingestion_runs", "app": "models", "pk_attr": "id"},
            bases=["Model"],
        ),
        ops.CreateModel(
            name="PolicyPassage",
            fields=[
                (
                    "id",
                    fields.UUIDField(
                        primary_key=True, default=uuid4, unique=True, db_index=True
                    ),
                ),
                (
                    "policy_document",
                    fields.ForeignKeyField(
                        "models.PolicyDocument",
                        source_field="policy_document_id",
                        db_constraint=True,
                        to_field="id",
                        related_name="passages",
                        on_delete=OnDelete.RESTRICT,
                    ),
                ),
                ("ordinal", fields.IntField()),
                (
                    "heading_path",
                    fields.JSONField(
                        encoder=functools.partial(dumps, separators=(",", ":")),
                        decoder=loads,
                    ),
                ),
                ("block_type", fields.CharField(max_length=30)),
                ("text", fields.TextField()),
                ("content_hash", fields.CharField(max_length=64)),
                ("start_line", fields.IntField()),
                ("end_line", fields.IntField()),
                ("is_deleted", fields.BooleanField(default=False, db_default=False)),
            ],
            options={
                "table": "policy_passages",
                "app": "models",
                "constraints": [
                    UniqueConstraint(
                        fields=("policy_document_id", "ordinal"),
                        name="uq_policy_passages_document_ordinal",
                    ),
                    CheckConstraint(
                        check="ordinal >= 0 AND start_line > 0 AND end_line >= start_line",
                        name="ck_policy_passages_location",
                    ),
                ],
                "pk_attr": "id",
            },
            bases=["Model"],
        ),
        ops.CreateModel(
            name="ShipmentEvent",
            fields=[
                (
                    "id",
                    fields.UUIDField(
                        primary_key=True, default=uuid4, unique=True, db_index=True
                    ),
                ),
                (
                    "order",
                    fields.ForeignKeyField(
                        "models.Order",
                        source_field="order_id",
                        db_constraint=True,
                        to_field="id",
                        related_name="shipment_events",
                        on_delete=OnDelete.RESTRICT,
                    ),
                ),
                (
                    "item",
                    fields.ForeignKeyField(
                        "models.OrderItem",
                        source_field="item_id",
                        null=True,
                        db_constraint=True,
                        to_field="id",
                        related_name="shipment_events",
                        on_delete=OnDelete.RESTRICT,
                    ),
                ),
                ("event_type", fields.CharField(max_length=40)),
                (
                    "occurred_at",
                    fields.DatetimeField(auto_now=False, auto_now_add=False),
                ),
                (
                    "details",
                    fields.JSONField(
                        null=True,
                        encoder=functools.partial(dumps, separators=(",", ":")),
                        decoder=loads,
                    ),
                ),
                ("is_deleted", fields.BooleanField(default=False, db_default=False)),
            ],
            options={
                "table": "shipment_events",
                "app": "models",
                "indexes": [Index(fields=["order_id", "occurred_at"])],
                "pk_attr": "id",
            },
            bases=["Model"],
        ),
        ops.RunSQL(
            sql=[
                (
                    "ALTER TABLE customers ADD CONSTRAINT unique_auth_subject "
                    "UNIQUE (auth_subject, auth_issuer)"
                ),
                (
                    "ALTER TABLE orders ADD CONSTRAINT ck_orders_status "
                    "CHECK (status IN ('placed', 'processing', 'shipped', 'delivered', 'cancelled'))"
                ),
                "ALTER TABLE orders ADD CONSTRAINT ck_orders_version CHECK (version > 0)",
                (
                    "ALTER TABLE order_items ADD CONSTRAINT ck_order_items_status "
                    "CHECK (status IN ('placed', 'processing', 'shipped', 'delivered', 'cancelled'))"
                ),
                "ALTER TABLE order_items ADD CONSTRAINT ck_order_items_quantity CHECK (quantity > 0)",
                "ALTER TABLE order_items ADD CONSTRAINT ck_order_items_version CHECK (version > 0)",
                (
                    "ALTER TABLE policy_versions ADD CONSTRAINT uq_policy_versions_type_version "
                    "UNIQUE (policy_type, version)"
                ),
                (
                    "ALTER TABLE policy_versions ADD CONSTRAINT ck_policy_versions_type "
                    "CHECK (policy_type IN ('return', 'damaged_item', 'cancellation'))"
                ),
                (
                    "ALTER TABLE policy_versions ADD CONSTRAINT ck_policy_versions_effective_range "
                    "CHECK (effective_until IS NULL OR effective_until > effective_from)"
                ),
                (
                    "ALTER TABLE action_previews ADD CONSTRAINT ck_action_previews_type "
                    "CHECK (action_type IN ('return', 'replacement', 'cancellation'))"
                ),
                (
                    "ALTER TABLE action_previews ADD CONSTRAINT ck_action_previews_decision "
                    "CHECK (decision IN ('eligible', 'ineligible', 'indeterminate'))"
                ),
                (
                    "ALTER TABLE action_previews ADD CONSTRAINT ck_action_previews_status "
                    "CHECK (status IN ('pending', 'rejected', 'consumed', 'expired'))"
                ),
                (
                    "ALTER TABLE action_previews ADD CONSTRAINT ck_action_previews_item_scope "
                    "CHECK ((action_type = 'cancellation' AND item_id IS NULL "
                    "AND item_version IS NULL) OR "
                    "(action_type IN ('return', 'replacement') AND item_id IS NOT NULL "
                    "AND item_version IS NOT NULL))"
                ),
                (
                    "ALTER TABLE action_previews ADD CONSTRAINT ck_action_previews_pending_eligible "
                    "CHECK (status <> 'pending' OR decision = 'eligible')"
                ),
                (
                    "ALTER TABLE action_previews ADD CONSTRAINT ck_action_previews_expiry "
                    "CHECK (expires_at > created_at)"
                ),
                (
                    "ALTER TABLE action_requests ADD CONSTRAINT ck_action_requests_type "
                    "CHECK (action_type IN ('return', 'replacement', 'cancellation'))"
                ),
                (
                    "ALTER TABLE action_requests ADD CONSTRAINT ck_action_requests_status "
                    "CHECK (status IN ('pending', 'succeeded', 'failed', 'unknown'))"
                ),
                (
                    "ALTER TABLE action_requests ADD CONSTRAINT ck_action_requests_item_scope "
                    "CHECK ((action_type = 'cancellation' AND item_id IS NULL) OR "
                    "(action_type IN ('return', 'replacement') AND item_id IS NOT NULL))"
                ),
                (
                    "CREATE UNIQUE INDEX uq_action_requests_open_item_action "
                    "ON action_requests (item_id, action_type) "
                    "WHERE action_type IN ('return', 'replacement') "
                    "AND status IN ('pending', 'succeeded', 'unknown')"
                ),
                (
                    "ALTER TABLE action_requests ADD CONSTRAINT "
                    "uq_action_requests_customer_idempotency_key "
                    "UNIQUE (customer_id, idempotency_key)"
                ),
                (
                    "CREATE UNIQUE INDEX uq_action_requests_open_cancellation "
                    "ON action_requests (order_id, action_type) "
                    "WHERE action_type = 'cancellation' "
                    "AND status IN ('pending', 'succeeded', 'unknown')"
                ),
                "ALTER TABLE policy_passages ADD CONSTRAINT uq_policy_passages_document_ordinal UNIQUE (policy_document_id, ordinal)",
                "ALTER TABLE policy_passages ADD CONSTRAINT ck_policy_passages_location CHECK (ordinal >= 0 AND start_line > 0 AND end_line >= start_line)",
                "CREATE INDEX ix_policy_passages_search ON policy_passages USING GIN (to_tsvector('english', text))",
                "CREATE INDEX ix_ingestion_runs_started_at ON ingestion_runs (started_at DESC)",
            ],
            reverse_sql=[
                "DROP INDEX ix_ingestion_runs_started_at",
                "DROP INDEX ix_policy_passages_search",
                "ALTER TABLE policy_passages DROP CONSTRAINT ck_policy_passages_location",
                "ALTER TABLE policy_passages DROP CONSTRAINT uq_policy_passages_document_ordinal",
                "DROP INDEX uq_action_requests_open_cancellation",
                (
                    "ALTER TABLE action_requests DROP CONSTRAINT "
                    "uq_action_requests_customer_idempotency_key"
                ),
                "DROP INDEX uq_action_requests_open_item_action",
                "ALTER TABLE action_requests DROP CONSTRAINT ck_action_requests_item_scope",
                "ALTER TABLE action_requests DROP CONSTRAINT ck_action_requests_status",
                "ALTER TABLE action_requests DROP CONSTRAINT ck_action_requests_type",
                "ALTER TABLE action_previews DROP CONSTRAINT ck_action_previews_expiry",
                "ALTER TABLE action_previews DROP CONSTRAINT ck_action_previews_pending_eligible",
                "ALTER TABLE action_previews DROP CONSTRAINT ck_action_previews_item_scope",
                "ALTER TABLE action_previews DROP CONSTRAINT ck_action_previews_status",
                "ALTER TABLE action_previews DROP CONSTRAINT ck_action_previews_decision",
                "ALTER TABLE action_previews DROP CONSTRAINT ck_action_previews_type",
                "ALTER TABLE policy_versions DROP CONSTRAINT ck_policy_versions_effective_range",
                "ALTER TABLE policy_versions DROP CONSTRAINT ck_policy_versions_type",
                "ALTER TABLE policy_versions DROP CONSTRAINT uq_policy_versions_type_version",
                "ALTER TABLE order_items DROP CONSTRAINT ck_order_items_version",
                "ALTER TABLE order_items DROP CONSTRAINT ck_order_items_quantity",
                "ALTER TABLE order_items DROP CONSTRAINT ck_order_items_status",
                "ALTER TABLE orders DROP CONSTRAINT ck_orders_version",
                "ALTER TABLE orders DROP CONSTRAINT ck_orders_status",
                "ALTER TABLE customers DROP CONSTRAINT unique_auth_subject",
            ],
        ),
    ]
