"""Backend readiness and customer API contract checks for MCP."""

import unittest
from asyncio import run
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from uuid import UUID, uuid4

import requests
from asgi_correlation_id import CorrelationIdMiddleware, correlation_id
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import ValidationError

from app.api.schemas.common import Page
from app.api.schemas.customer import CustomerResponse
from app.api.schemas.order import (
    OrderDetail,
    OrderFacts,
    OrderSummary,
    ShipmentEventResponse,
)
from app.db.models.orders import OrderStatus
from mcp_server.__main__ import main
from mcp_server.backend import (
    BackendAuthenticationError,
    BackendClient,
    BackendError,
    BackendNotFoundError,
)
from mcp_server.config import mcp_server_settings
from mcp_server.schemas import (
    MAX_PAGE_LIMIT,
    ToolErrorCode,
    ToolOutcome,
    ToolOutcomeStatus,
    bound_page_outcome,
    bound_single_outcome,
    serialized_byte_size,
)
from mcp_server.server import create_server, database_lifespan
from mcp_server.tools.customer import me
from mcp_server.tools.order import (
    get_order,
    get_order_facts,
    get_orders,
    get_shipment_events,
)


def _sample_customer(display_name: str = "Customer A") -> CustomerResponse:
    return CustomerResponse(
        id=UUID("5a9051c3-c7f6-41f2-ba6a-1876a42c8799"),
        display_name=display_name,
        created_at=datetime(2026, 12, 14, 6, 4, 35, tzinfo=UTC),
    )


def _sample_order_detail(order_id: UUID) -> OrderDetail:
    now = datetime(2026, 12, 14, 6, 4, 35, tzinfo=UTC)
    return OrderDetail(
        id=order_id,
        status=OrderStatus.PLACED,
        version=1,
        created_at=now,
        updated_at=now,
        items=[],
    )


def _sample_shipment_event(
    order_id: UUID, *, tracking_number: str = "TRK-1"
) -> ShipmentEventResponse:
    return ShipmentEventResponse(
        id=uuid4(),
        order_id=order_id,
        item_id=None,
        event_type="in_transit",
        occurred_at=datetime(2026, 12, 15, 10, 0, 0, tzinfo=UTC),
        details={"carrier": "Aftership", "tracking_number": tracking_number},
    )


class BackendClientTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = BackendClient("http://localhost:9000/", timeout=2)

    def test_readiness_requires_ready_response(self) -> None:
        ready = Mock(status_code=200, json=lambda: {"status": "ready"})
        with patch("mcp_server.backend.requests.get", return_value=ready) as get:
            self.client.check_app_server()
        get.assert_called_once_with("http://localhost:9000/health/ready", timeout=2)

        unavailable = Mock(status_code=503)
        with patch("mcp_server.backend.requests.get", return_value=unavailable):
            with self.assertRaisesRegex(BackendError, "HTTP 503"):
                self.client.check_app_server()

    def test_readiness_rejects_transport_failure(self) -> None:
        with patch("mcp_server.backend.requests.get", side_effect=requests.Timeout):
            with self.assertRaisesRegex(BackendError, "readiness check failed"):
                self.client.check_app_server()

    def test_customer_uses_caller_token_and_validates_profile(self) -> None:
        response = Mock(
            status_code=200,
            json=lambda: {
                "id": "5a9051c3-c7f6-41f2-ba6a-1876a42c8799",
                "display_name": "Customer A",
                "created_at": "2026-12-14T06:04:35.559684Z",
            },
        )
        with patch("mcp_server.backend.requests.request", return_value=response) as get:
            customer = self.client.request(
                "GET",
                "/api/v1/me",
                CustomerResponse,
                headers={"Authorization": "Bearer example-token"},
            )
        self.assertEqual(customer.display_name, "Customer A")
        get.assert_called_once_with(
            "GET",
            "http://localhost:9000/api/v1/me",
            headers={"Authorization": "Bearer example-token"},
            params=None,
            json=None,
            timeout=2,
        )

    def test_customer_authentication_failure_is_distinct(self) -> None:
        with patch(
            "mcp_server.backend.requests.request", return_value=Mock(status_code=401)
        ):
            with self.assertRaises(BackendAuthenticationError):
                self.client.request("GET", "/api/v1/me", CustomerResponse)

    def test_missing_order_is_distinct_from_backend_failure(self) -> None:
        with patch(
            "mcp_server.backend.requests.request", return_value=Mock(status_code=404)
        ):
            with self.assertRaises(BackendNotFoundError):
                self.client.request("GET", "/api/v1/orders/missing", OrderDetail)

    def test_forwards_active_correlation_id_header(self) -> None:
        response = Mock(
            status_code=200,
            json=lambda: {
                "id": "5a9051c3-c7f6-41f2-ba6a-1876a42c8799",
                "display_name": "Customer A",
                "created_at": "2026-12-14T06:04:35.559684Z",
            },
        )
        token = correlation_id.set("1234567890abcdef1234567890abcdef")
        try:
            with patch(
                "mcp_server.backend.requests.request", return_value=response
            ) as req:
                self.client.request(
                    "GET",
                    "/api/v1/me",
                    CustomerResponse,
                    headers={"Authorization": "Bearer example-token"},
                )
        finally:
            correlation_id.reset(token)

        req.assert_called_once_with(
            "GET",
            "http://localhost:9000/api/v1/me",
            headers={
                "Authorization": "Bearer example-token",
                "X-Correlation-ID": "1234567890abcdef1234567890abcdef",
            },
            params=None,
            json=None,
            timeout=2,
        )


class ToolOutcomeTests(unittest.TestCase):
    def test_validates_outcome_invariants(self) -> None:
        with self.assertRaises(ValidationError):
            ToolOutcome[CustomerResponse](status=ToolOutcomeStatus.OK, data=None)
        with self.assertRaises(ValidationError):
            ToolOutcome[CustomerResponse](
                status=ToolOutcomeStatus.NOT_FOUND,
                data=_sample_customer(),
                error_code=ToolErrorCode.ORDER_NOT_FOUND,
                message="Order not found.",
            )
        with self.assertRaises(ValidationError):
            ToolOutcome[CustomerResponse](
                status=ToolOutcomeStatus.UNAVAILABLE,
                error_code=ToolErrorCode.BACKEND_UNAVAILABLE,
                message="Unavailable.",
                truncated=True,
            )

    def test_bound_single_outcome_rejects_oversized_payload(self) -> None:
        customer = _sample_customer(display_name="A" * 500)
        outcome = bound_single_outcome(customer, max_bytes=120)
        self.assertEqual(outcome.status, ToolOutcomeStatus.UNAVAILABLE)
        self.assertEqual(outcome.error_code, ToolErrorCode.RESPONSE_TOO_LARGE)
        self.assertIsNone(outcome.data)

    def test_bound_page_outcome_trims_trailing_items_and_marks_has_more(self) -> None:
        order_id = UUID("522bb743-e947-56e3-ae8c-d4d1f204be97")
        events = [
            _sample_shipment_event(order_id, tracking_number=f"TRK-{index}")
            for index in range(5)
        ]
        page = Page[ShipmentEventResponse](
            items=events, total=5, limit=5, offset=0, has_more=False
        )
        one_item_size = serialized_byte_size(
            ToolOutcome[Page[ShipmentEventResponse]].ok(
                page.model_copy(update={"items": events[:1], "has_more": True}),
                truncated=True,
            )
        )
        outcome = bound_page_outcome(page, max_bytes=one_item_size + 40)

        self.assertEqual(outcome.status, ToolOutcomeStatus.OK)
        self.assertTrue(outcome.truncated)
        self.assertIsNotNone(outcome.data)
        assert outcome.data is not None
        self.assertEqual(len(outcome.data.items), 1)
        self.assertTrue(outcome.data.has_more)
        self.assertLessEqual(serialized_byte_size(outcome), one_item_size + 40)

    def test_bound_page_outcome_returns_unavailable_when_first_item_too_large(
        self,
    ) -> None:
        order_id = UUID("522bb743-e947-56e3-ae8c-d4d1f204be97")
        page = Page[ShipmentEventResponse](
            items=[_sample_shipment_event(order_id)],
            total=1,
            limit=20,
            offset=0,
            has_more=False,
        )
        outcome = bound_page_outcome(page, max_bytes=64)
        self.assertEqual(outcome.status, ToolOutcomeStatus.UNAVAILABLE)
        self.assertEqual(outcome.error_code, ToolErrorCode.RESPONSE_TOO_LARGE)
        self.assertIsNone(outcome.data)


class CustomerToolTests(unittest.TestCase):
    def test_forwards_full_bearer_header(self) -> None:
        backend = Mock()
        expected = _sample_customer()
        backend.request.return_value = expected

        actual = me(
            SimpleNamespace(headers={"authorization": "Bearer example-token"}),
            backend,
        )

        self.assertEqual(actual.status, ToolOutcomeStatus.OK)
        self.assertEqual(actual.data, expected)
        self.assertFalse(actual.truncated)
        backend.request.assert_called_once_with(
            "GET",
            "/api/v1/me",
            CustomerResponse,
            headers={"Authorization": "Bearer example-token"},
        )

    def test_missing_token_does_not_call_backend(self) -> None:
        backend = Mock()
        with self.assertRaises(ToolError):
            me(SimpleNamespace(headers={}), backend)
        backend.request.assert_not_called()

    def test_backend_failure_returns_unavailable_outcome(self) -> None:
        backend = Mock()
        backend.request.side_effect = BackendError("timeout")

        outcome = me(
            SimpleNamespace(headers={"Authorization": "Bearer example-token"}),
            backend,
        )

        self.assertEqual(outcome.status, ToolOutcomeStatus.UNAVAILABLE)
        self.assertEqual(outcome.error_code, ToolErrorCode.BACKEND_UNAVAILABLE)
        self.assertIsNone(outcome.data)


class OrderToolTests(unittest.TestCase):
    def test_orders_list_forwards_pagination_and_returns_ok(self) -> None:
        backend = Mock()
        expected = Page[OrderSummary](
            items=[], total=0, limit=10, offset=5, has_more=False
        )
        backend.request.return_value = expected

        outcome = get_orders(
            SimpleNamespace(headers={"Authorization": "Bearer example-token"}),
            backend,
            limit=10,
            offset=5,
        )

        self.assertEqual(outcome.status, ToolOutcomeStatus.OK)
        self.assertEqual(outcome.data, expected)
        backend.request.assert_called_once_with(
            "GET",
            "/api/v1/orders",
            Page[OrderSummary],
            headers={"Authorization": "Bearer example-token"},
            params={"limit": 10, "offset": 5},
        )

    def test_single_order_uses_detail_schema(self) -> None:
        backend = Mock()
        order_id = UUID("522bb743-e947-56e3-ae8c-d4d1f204be97")
        expected = _sample_order_detail(order_id)
        backend.request.return_value = expected

        outcome = get_order(
            SimpleNamespace(headers={"Authorization": "Bearer example-token"}),
            order_id,
            backend,
        )

        self.assertEqual(outcome.status, ToolOutcomeStatus.OK)
        self.assertEqual(outcome.data, expected)
        backend.request.assert_called_once_with(
            "GET",
            f"/api/v1/orders/{order_id}",
            OrderDetail,
            headers={"Authorization": "Bearer example-token"},
        )

    def test_order_not_found_returns_not_found_outcome(self) -> None:
        backend = Mock()
        backend.request.side_effect = BackendNotFoundError("Backend resource not found")

        outcome = get_order(
            SimpleNamespace(headers={"Authorization": "Bearer example-token"}),
            UUID("522bb743-e947-56e3-ae8c-d4d1f204be97"),
            backend,
        )

        self.assertEqual(outcome.status, ToolOutcomeStatus.NOT_FOUND)
        self.assertEqual(outcome.error_code, ToolErrorCode.ORDER_NOT_FOUND)
        self.assertIsNone(outcome.data)

    def test_order_facts_uses_customer_route(self) -> None:
        backend = Mock()
        order_id = UUID("522bb743-e947-56e3-ae8c-d4d1f204be97")
        expected = OrderFacts(
            order=_sample_order_detail(order_id), latest_shipment=None
        )
        backend.request.return_value = expected

        outcome = get_order_facts(
            SimpleNamespace(headers={"Authorization": "Bearer example-token"}),
            order_id,
            backend,
        )

        self.assertEqual(outcome.status, ToolOutcomeStatus.OK)
        self.assertEqual(outcome.data, expected)
        backend.request.assert_called_once_with(
            "GET",
            f"/api/v1/orders/{order_id}/facts",
            OrderFacts,
            headers={"Authorization": "Bearer example-token"},
        )

    def test_order_facts_distinguishes_not_found_unavailable_and_auth(self) -> None:
        order_id = UUID("522bb743-e947-56e3-ae8c-d4d1f204be97")
        ctx = SimpleNamespace(headers={"Authorization": "Bearer example-token"})

        backend = Mock()
        backend.request.side_effect = BackendNotFoundError("missing")
        missing = get_order_facts(ctx, order_id, backend)
        self.assertEqual(missing.status, ToolOutcomeStatus.NOT_FOUND)
        self.assertEqual(missing.error_code, ToolErrorCode.ORDER_NOT_FOUND)

        backend.request.side_effect = BackendError("upstream 503")
        unavailable = get_order_facts(ctx, order_id, backend)
        self.assertEqual(unavailable.status, ToolOutcomeStatus.UNAVAILABLE)
        self.assertEqual(unavailable.error_code, ToolErrorCode.BACKEND_UNAVAILABLE)

        backend.request.side_effect = BackendAuthenticationError("expired")
        with self.assertRaisesRegex(ToolError, "Customer authentication failed"):
            get_order_facts(ctx, order_id, backend)

    def test_shipment_events_uses_customer_route_with_paging(self) -> None:
        backend = Mock()
        order_id = UUID("522bb743-e947-56e3-ae8c-d4d1f204be97")
        expected = Page[ShipmentEventResponse](
            items=[_sample_shipment_event(order_id)],
            total=1,
            limit=20,
            offset=0,
            has_more=False,
        )
        backend.request.return_value = expected

        outcome = get_shipment_events(
            SimpleNamespace(headers={"Authorization": "Bearer example-token"}),
            order_id,
            backend,
            limit=20,
            offset=0,
        )

        self.assertEqual(outcome.status, ToolOutcomeStatus.OK)
        self.assertEqual(outcome.data, expected)
        backend.request.assert_called_once_with(
            "GET",
            f"/api/v1/orders/{order_id}/shipment-events",
            Page[ShipmentEventResponse],
            headers={"Authorization": "Bearer example-token"},
            params={"limit": 20, "offset": 0},
        )

    def test_shipment_events_rejects_invalid_pagination_without_calling_backend(
        self,
    ) -> None:
        backend = Mock()
        order_id = UUID("522bb743-e947-56e3-ae8c-d4d1f204be97")
        ctx = SimpleNamespace(headers={"Authorization": "Bearer example-token"})
        for limit, offset in ((0, 0), (MAX_PAGE_LIMIT + 1, 0), (10, -1)):
            with self.subTest(limit=limit, offset=offset):
                with self.assertRaises(ToolError):
                    get_shipment_events(
                        ctx, order_id, backend, limit=limit, offset=offset
                    )
        backend.request.assert_not_called()

    def test_discovery_exposes_typed_outcomes_and_bounded_paging(self) -> None:
        tools = {
            tool.name: tool
            for tool in run(
                create_server(Mock(), "postgresql://example/policy").list_tools()
            )
        }
        self.assertIn("order_id", tools["get_order"].input_schema["properties"])

        shipment_inputs = tools["get_shipment_events"].input_schema["properties"]
        self.assertEqual(shipment_inputs["limit"]["maximum"], MAX_PAGE_LIMIT)
        self.assertEqual(shipment_inputs["limit"]["default"], 20)
        self.assertEqual(shipment_inputs["offset"]["minimum"], 0)
        self.assertEqual(shipment_inputs["offset"]["default"], 0)

        for name, tool in tools.items():
            with self.subTest(tool=name):
                self.assertIsNotNone(tool.output_schema)
                assert tool.output_schema is not None
                props = tool.output_schema["properties"]
                self.assertEqual(
                    set(props),
                    {"status", "data", "error_code", "message", "truncated"},
                )
                self.assertTrue(tool.annotations.read_only_hint)


class MCPDatabaseLifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_database_opens_and_closes_with_server_lifespan(self) -> None:
        database = Mock(execute_query=AsyncMock())
        with (
            patch("mcp_server.server.Tortoise.init", new_callable=AsyncMock) as init,
            patch("mcp_server.server.Tortoise.get_connection", return_value=database),
            patch(
                "mcp_server.server.Tortoise.close_connections", new_callable=AsyncMock
            ) as close,
        ):
            async with database_lifespan(
                Mock(), "postgresql://example/policy"
            ) as actual:
                self.assertIs(actual, database)
                close.assert_not_awaited()

        init.assert_awaited_once()
        database.execute_query.assert_awaited_once_with("SELECT 1")
        close.assert_awaited_once_with()


class MCPStartupTests(unittest.TestCase):
    def test_starts_server_after_backend_is_ready(self) -> None:
        with (
            patch("mcp_server.__main__.setup_logging") as setup_logging,
            patch("mcp_server.__main__.BackendClient") as backend_class,
            patch("mcp_server.__main__.create_server") as create_server,
            patch("mcp_server.__main__.uvicorn.run") as uvicorn_run,
        ):
            main()

        setup_logging.assert_called_once_with()
        backend_class.return_value.check_app_server.assert_called_once_with()
        create_server.assert_called_once_with(
            backend_class.return_value, mcp_server_settings.database_url
        )
        create_server.return_value.streamable_http_app.assert_called_once_with(
            host=mcp_server_settings.mcp_host
        )
        app = create_server.return_value.streamable_http_app.return_value
        app.add_middleware.assert_called_once_with(
            CorrelationIdMiddleware,
            header_name="X-Correlation-ID",
        )
        uvicorn_run.assert_called_once_with(
            app,
            host=mcp_server_settings.mcp_host,
            port=mcp_server_settings.mcp_port,
            log_level=mcp_server_settings.log_level.lower(),
            log_config=None,
        )

    def test_backend_must_be_ready_before_server_starts(self) -> None:
        with (
            patch("mcp_server.__main__.setup_logging"),
            patch("mcp_server.__main__.BackendClient") as backend_class,
            patch("mcp_server.__main__.create_server") as create_server,
            patch("mcp_server.__main__.uvicorn.run") as uvicorn_run,
        ):
            backend_class.return_value.check_app_server.side_effect = BackendError(
                "Backend is not ready"
            )
            with self.assertRaises(SystemExit) as error:
                main()

        self.assertEqual(error.exception.code, 1)
        create_server.assert_not_called()
        uvicorn_run.assert_not_called()
