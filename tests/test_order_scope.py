"""Customer ownership checks before returning order data."""

import unittest
from unittest.mock import AsyncMock
from uuid import uuid4

from app.api.routes.order import get_order_facts
from app.api.services.order import OrderService
from app.core.exceptions import ResourceNotFoundError
from app.db.models.customers import Customer


class OrderScopeTests(unittest.IsolatedAsyncioTestCase):
    async def test_order_facts_route_passes_authenticated_customer(self) -> None:
        customer = Customer(id=uuid4(), auth_issuer="issuer", auth_subject="subject")
        order_id = uuid4()
        service = AsyncMock()

        result = await get_order_facts(service, customer, order_id)

        self.assertIs(result, service.get_order_facts.return_value)
        service.get_order_facts.assert_awaited_once_with(customer, order_id)

    async def test_order_lookup_uses_authenticated_customer_id(self) -> None:
        customer = Customer(id=uuid4(), auth_issuer="issuer", auth_subject="subject")
        order_id = uuid4()
        order_repository = AsyncMock()
        order_repository.get_order.return_value = None
        shipment_repository = AsyncMock()
        service = OrderService(order_repository, shipment_repository)

        with self.assertRaises(ResourceNotFoundError):
            await service.get_order(customer, order_id)

        order_repository.get_order.assert_awaited_once_with(
            customer_id=customer.id, order_id=order_id
        )
        order_repository.get_items.assert_not_awaited()

    async def test_shipment_events_do_not_load_for_unknown_owned_order(self) -> None:
        customer = Customer(id=uuid4(), auth_issuer="issuer", auth_subject="subject")
        order_id = uuid4()
        order_repository = AsyncMock()
        order_repository.get_order.return_value = None
        shipment_repository = AsyncMock()
        service = OrderService(order_repository, shipment_repository)

        with self.assertRaises(ResourceNotFoundError):
            await service.get_order_shipment_events(customer, order_id, 20, 0)

        shipment_repository.get_shipments.assert_not_awaited()

    async def test_order_facts_check_ownership_before_shipment(self) -> None:
        customer = Customer(id=uuid4(), auth_issuer="issuer", auth_subject="subject")
        order_id = uuid4()
        order_repository = AsyncMock()
        order_repository.get_order.return_value = None
        shipment_repository = AsyncMock()
        service = OrderService(order_repository, shipment_repository)

        with self.assertRaises(ResourceNotFoundError):
            await service.get_order_facts(customer, order_id)

        order_repository.get_order.assert_awaited_once_with(
            customer_id=customer.id, order_id=order_id
        )
        shipment_repository.get_latest_shipment.assert_not_awaited()

    async def test_order_list_passes_customer_to_repository(self) -> None:
        customer = Customer(id=uuid4(), auth_issuer="issuer", auth_subject="subject")
        order_repository = AsyncMock()
        order_repository.get_orders.return_value = ([], 0)
        service = OrderService(order_repository, AsyncMock())

        page = await service.get_orders(customer, 20, 0)

        self.assertEqual(page.total, 0)
        self.assertFalse(page.has_more)
        order_repository.get_orders.assert_awaited_once_with(
            customer_id=customer.id, limit=20, offset=0
        )
