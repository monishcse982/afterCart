"""Load repeatable synthetic data for the deterministic backend demo."""

import argparse
import asyncio
import hashlib
import json
import os
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

from tortoise.expressions import Q
from tortoise.transactions import in_transaction

from app.db.models.customers import Customer
from app.db.models.order_items import OrderItem, OrderItemStatus
from app.db.models.orders import Order, OrderStatus
from app.db.models.policy_documents import PolicyDocument
from app.db.models.policy_versions import PolicyType, PolicyVersion
from app.db.models.shipment_events import ShipmentEvent
from app.db.session import close_db, init_db

SEED_VERSION = "v1"
FIXTURE_DIR = Path(__file__).resolve().parents[2] / "fixtures" / "policies"


def fixture_id(*parts: object) -> UUID:
    return uuid5(NAMESPACE_URL, "aftercart/seed/" + "/".join(map(str, parts)))


def delivered_on(as_of: date, days_ago: int | None) -> date | None:
    return as_of - timedelta(days=days_ago) if days_ago is not None else None


async def seed_policies(connection) -> dict[str, str]:
    manifest = json.loads((FIXTURE_DIR / "manifest.json").read_text())
    result = {}
    for fixture in manifest:
        policy_type = PolicyType(fixture["policy_type"])
        version_name = fixture["version"]
        effective_from = datetime.fromisoformat(
            fixture["effective_from"].replace("Z", "+00:00")
        ).astimezone(UTC)
        version_id = fixture_id(SEED_VERSION, "policy", policy_type.value, version_name)
        content = (FIXTURE_DIR / fixture["file"]).read_text().strip() + "\n"
        content_hash = hashlib.sha256(content.encode()).hexdigest()
        document_id = fixture_id(
            SEED_VERSION, "document", policy_type.value, version_name
        )

        version = await PolicyVersion.get_or_none(
            policy_type=policy_type, version=version_name, using_db=connection
        )
        if version is None:
            conflicting = await (
                PolicyVersion.filter(
                    Q(effective_until__isnull=True)
                    | Q(effective_until__gt=effective_from),
                    policy_type=policy_type,
                    is_published=True,
                    is_deleted=False,
                )
                .using_db(connection)
                .exists()
            )
            if conflicting:
                raise ValueError(
                    f"Published {policy_type.value} policy overlaps the seed policy"
                )
            version = await PolicyVersion.create(
                id=version_id,
                policy_type=policy_type,
                version=version_name,
                rule_config=fixture["rule_config"],
                effective_from=effective_from,
                effective_until=None,
                is_published=True,
                using_db=connection,
            )
        elif (
            version.rule_config != fixture["rule_config"]
            or version.effective_from != effective_from
            or not version.is_published
            or version.is_deleted
        ):
            raise ValueError(f"Seed policy {policy_type.value} has changed in the DB")

        document = await PolicyDocument.get_or_none(
            policy_version_id=version.id, using_db=connection
        )
        if document is None:
            await PolicyDocument.create(
                id=document_id,
                policy_version_id=version.id,
                source=fixture["source"],
                title=fixture["title"],
                content=content,
                content_hash=content_hash,
                using_db=connection,
            )
        elif (
            document.policy_version_id != version.id
            or document.source != fixture["source"]
            or document.title != fixture["title"]
            or document.content_hash != content_hash
            or document.content != content
            or document.is_deleted
        ):
            raise ValueError(f"Seed document {policy_type.value} has changed in the DB")
        result[policy_type.value] = str(version.id)
    return result


ORDER_FIXTURES = (
    {
        "key": "placed",
        "status": OrderStatus.PLACED,
        "items": (
            (
                "placed_item",
                "SEED-PL",
                "Unshipped lamp",
                OrderItemStatus.PLACED,
                None,
                False,
            ),
        ),
        "events": (),
    },
    {
        "key": "processing",
        "status": OrderStatus.PROCESSING,
        "items": (
            (
                "processing_item",
                "SEED-PR",
                "Packing mug",
                OrderItemStatus.PROCESSING,
                None,
                False,
            ),
        ),
        "events": (),
    },
    {
        "key": "shipped",
        "status": OrderStatus.SHIPPED,
        "items": (
            (
                "shipped_item",
                "SEED-SH",
                "Travelling bag",
                OrderItemStatus.SHIPPED,
                None,
                False,
            ),
        ),
        "events": (
            ("shipped", "shipped_item", 2, "Warehouse"),
            ("in_transit", "shipped_item", 1, "Sorting centre"),
        ),
    },
    {
        "key": "delivered",
        "status": OrderStatus.DELIVERED,
        "items": (
            (
                "return_eligible",
                "SEED-RE",
                "Blue shirt",
                OrderItemStatus.DELIVERED,
                5,
                False,
            ),
            (
                "replacement_eligible",
                "SEED-RP",
                "Damaged kettle",
                OrderItemStatus.DELIVERED,
                3,
                False,
            ),
            (
                "return_boundary",
                "SEED-RB",
                "Boundary book",
                OrderItemStatus.DELIVERED,
                30,
                False,
            ),
            (
                "return_expired",
                "SEED-RX",
                "Old shoes",
                OrderItemStatus.DELIVERED,
                40,
                False,
            ),
            (
                "missing_delivery_date",
                "SEED-MD",
                "Undated clock",
                OrderItemStatus.DELIVERED,
                None,
                False,
            ),
            (
                "deleted_item",
                "SEED-DI",
                "Hidden item",
                OrderItemStatus.DELIVERED,
                2,
                True,
            ),
        ),
        "events": (("delivered", "return_eligible", 5, "Front door"),),
    },
    {
        "key": "cancelled",
        "status": OrderStatus.CANCELLED,
        "items": (
            (
                "cancelled_item",
                "SEED-CA",
                "Cancelled plate",
                OrderItemStatus.CANCELLED,
                None,
                False,
            ),
        ),
        "events": (),
    },
    {
        "key": "deleted_order",
        "status": OrderStatus.PLACED,
        "is_deleted": True,
        "items": (
            (
                "hidden_item",
                "SEED-HI",
                "Hidden order item",
                OrderItemStatus.PLACED,
                None,
                False,
            ),
        ),
        "events": (),
    },
)


async def seed_order(connection, customer_id: UUID, fixture: dict, as_of: date) -> dict:
    key = fixture["key"]
    order_id = fixture_id(SEED_VERSION, customer_id, "order", key)
    order = await Order.get_or_none(id=order_id, using_db=connection)
    if order is None:
        order = await Order.create(
            id=order_id,
            customer_id=customer_id,
            status=fixture["status"],
            is_deleted=fixture.get("is_deleted", False),
            using_db=connection,
        )
    elif order.customer_id != customer_id:
        raise ValueError(f"Seed order {key} belongs to another customer")

    item_ids = {}
    for item_key, sku, name, status, days_ago, is_deleted in fixture["items"]:
        item_id = fixture_id(SEED_VERSION, customer_id, "item", key, item_key)
        expected_delivery_date = delivered_on(as_of, days_ago)
        item = await OrderItem.get_or_none(id=item_id, using_db=connection)
        if item is None:
            await OrderItem.create(
                id=item_id,
                order_id=order.id,
                sku=sku,
                name=name,
                quantity=1,
                status=status,
                delivered_on=expected_delivery_date,
                is_deleted=is_deleted,
                using_db=connection,
            )
        elif item.order_id != order.id:
            raise ValueError(f"Seed item {item_key} belongs to another order")
        elif item.delivered_on != expected_delivery_date:
            raise ValueError(
                f"Seed item {item_key} has a different delivery date; "
                "rerun with the original --as-of date"
            )
        item_ids[item_key] = str(item_id)

    for index, (event_type, item_key, days_ago, location) in enumerate(
        fixture["events"]
    ):
        event_id = fixture_id(SEED_VERSION, customer_id, "event", key, index)
        expected_occurrence = datetime.combine(
            as_of - timedelta(days=days_ago), time(12), tzinfo=UTC
        )
        event = await ShipmentEvent.get_or_none(id=event_id, using_db=connection)
        if event is None:
            await ShipmentEvent.create(
                id=event_id,
                order_id=order.id,
                item_id=UUID(item_ids[item_key]),
                event_type=event_type,
                occurred_at=expected_occurrence,
                details={"location": location, "carrier": "Seed Express"},
                using_db=connection,
            )
        elif event.order_id != order.id or event.item_id != UUID(item_ids[item_key]):
            raise ValueError(f"Seed event {event_type} belongs to another order")
        elif event.occurred_at != expected_occurrence:
            raise ValueError(
                f"Seed event {event_type} has a different date; "
                "rerun with the original --as-of date"
            )

    return {"order_id": str(order.id), "items": item_ids}


async def seed(customer_id: UUID, as_of: date, other_customer_id: UUID | None) -> dict:
    await init_db()
    try:
        async with in_transaction() as connection:
            customer = await Customer.select_for_update(
                using_db=connection
            ).get_or_none(id=customer_id, is_deleted=False)
            if customer is None:
                raise ValueError(
                    "Customer not found; call GET /api/v1/me with a Cognito "
                    "access token first"
                )
            if other_customer_id is not None:
                if other_customer_id == customer_id:
                    raise ValueError(
                        "Other customer must differ from the primary customer"
                    )
                other_customer = await Customer.select_for_update(
                    using_db=connection
                ).get_or_none(id=other_customer_id, is_deleted=False)
                if other_customer is None:
                    raise ValueError("Other customer not found")

            policies = await seed_policies(connection)
            orders = {}
            for fixture in ORDER_FIXTURES:
                orders[fixture["key"]] = await seed_order(
                    connection, customer_id, fixture, as_of
                )
            if other_customer_id is not None:
                orders["other_customer"] = await seed_order(
                    connection,
                    other_customer_id,
                    {
                        "key": "other_customer",
                        "status": OrderStatus.DELIVERED,
                        "items": (
                            (
                                "private_item",
                                "SEED-OC",
                                "Private book",
                                OrderItemStatus.DELIVERED,
                                2,
                                False,
                            ),
                        ),
                        "events": (),
                    },
                    as_of,
                )
        return {
            "seed_version": SEED_VERSION,
            "as_of": as_of.isoformat(),
            "policies": policies,
            "orders": orders,
        }
    finally:
        await close_db()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--customer-id",
        default=os.environ.get("SEED_CUSTOMER_ID"),
        required="SEED_CUSTOMER_ID" not in os.environ,
        type=UUID,
        help="ID returned by the authenticated GET /api/v1/me endpoint",
    )
    parser.add_argument(
        "--other-customer-id",
        default=os.environ.get("SEED_OTHER_CUSTOMER_ID"),
        type=UUID,
        help="Optional second real customer for ownership checks",
    )
    parser.add_argument(
        "--as-of",
        default=os.environ.get("SEED_AS_OF", datetime.now(UTC).date().isoformat()),
        type=date.fromisoformat,
        help="Reference UTC date for delivery offsets (YYYY-MM-DD)",
    )
    args = parser.parse_args()
    result = asyncio.run(seed(args.customer_id, args.as_of, args.other_customer_id))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
