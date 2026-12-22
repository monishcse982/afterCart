"""Structured logging and MCP tool logging middleware checks."""

import json
import logging
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from mcp.types import CallToolResult, TextContent

from mcp_server.log_config import JsonFormatter, PlainFormatter
from mcp_server.middleware import ToolLoggingMiddleware
from mcp_server.server import create_server


class LogFormatterTests(unittest.TestCase):
    def _make_record(
        self, message: str, *, fields: dict | None = None
    ) -> logging.LogRecord:
        record = logging.LogRecord(
            name="mcp_server.middleware",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg=message,
            args=(),
            exc_info=None,
        )
        record.correlation_id = "1234567890abcdef1234567890abcdef"
        if fields is not None:
            record.fields = fields
        return record

    def test_json_formatter_merges_fields_without_overwriting_envelope(self) -> None:
        record = self._make_record(
            "MCP tool call completed",
            fields={
                "tool": "search_policy",
                "outcome": "ok",
                "duration_ms": 12.5,
                "level": "SPOOF",
                "correlation_id": "spoof",
                "exception": "spoof",
            },
        )

        payload = json.loads(JsonFormatter().format(record))

        self.assertEqual(payload["level"], "INFO")
        self.assertEqual(payload["correlation_id"], "1234567890abcdef1234567890abcdef")
        self.assertNotIn("exception", payload)
        self.assertEqual(payload["tool"], "search_policy")
        self.assertEqual(payload["outcome"], "ok")
        self.assertEqual(payload["duration_ms"], 12.5)

    def test_plain_formatter_appends_non_none_fields(self) -> None:
        formatter = PlainFormatter(
            fmt="[%(levelname)s] [%(correlation_id)s] %(message)s"
        )
        record = self._make_record(
            "MCP tool call completed",
            fields={
                "tool": "get_order_facts",
                "outcome": "ok",
                "error_code": None,
                "duration_ms": 8.1,
            },
        )

        formatted = formatter.format(record)

        self.assertEqual(
            formatted,
            "[INFO] [1234567890abcdef1234567890abcdef] MCP tool call completed "
            "tool=get_order_facts outcome=ok duration_ms=8.1",
        )


class ToolLoggingMiddlewareTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.middleware = ToolLoggingMiddleware()

    async def test_passes_through_non_tool_methods_without_tool_log(self) -> None:
        ctx = SimpleNamespace(method="tools/list", params=None)
        call_next = AsyncMock(return_value={"tools": []})

        with self.assertNoLogs("mcp_server.middleware", level="INFO"):
            result = await self.middleware(ctx, call_next)

        self.assertEqual(result, {"tools": []})
        call_next.assert_awaited_once_with(ctx)

    async def test_logs_policy_search_outcome_and_versions_without_query(self) -> None:
        ctx = SimpleNamespace(
            method="tools/call",
            params={
                "name": "search_policy",
                "arguments": {"query": "secret customer text"},
            },
        )
        response = {
            "isError": False,
            "structuredContent": {
                "status": "ok",
                "error_code": None,
                "truncated": False,
                "data": {
                    "items": [
                        {"version": "AFTER_CART_V2", "text": "passage body"},
                        {"version": "AFTER_CART_V1", "text": "other body"},
                        {"version": "AFTER_CART_V2", "text": "duplicate version"},
                    ]
                },
            },
        }
        call_next = AsyncMock(return_value=response)

        with self.assertLogs("mcp_server.middleware", level="INFO") as captured:
            actual = await self.middleware(ctx, call_next)

        self.assertIs(actual, response)
        record = captured.records[0]
        self.assertEqual(record.levelno, logging.INFO)
        self.assertEqual(record.fields["tool"], "search_policy")
        self.assertEqual(record.fields["outcome"], "ok")
        self.assertEqual(record.fields["result_count"], 3)
        self.assertEqual(
            record.fields["policy_versions"], ["AFTER_CART_V1", "AFTER_CART_V2"]
        )
        self.assertIsInstance(record.fields["duration_ms"], float)
        serialized = json.dumps(record.fields)
        self.assertNotIn("secret customer text", serialized)
        self.assertNotIn("passage body", serialized)

    async def test_logs_not_found_at_info_and_unavailable_at_warning(self) -> None:
        ctx = SimpleNamespace(
            method="tools/call",
            params={"name": "get_order_facts", "arguments": {}},
        )
        not_found = {
            "isError": False,
            "structuredContent": {
                "status": "not_found",
                "error_code": "order_not_found",
                "truncated": False,
                "data": None,
            },
        }
        with self.assertLogs("mcp_server.middleware", level="INFO") as captured:
            await self.middleware(ctx, AsyncMock(return_value=not_found))
        self.assertEqual(captured.records[0].levelno, logging.INFO)
        self.assertEqual(captured.records[0].fields["outcome"], "not_found")
        self.assertEqual(captured.records[0].fields["error_code"], "order_not_found")

        unavailable = CallToolResult(
            content=[TextContent(type="text", text="{}")],
            is_error=False,
            structured_content={
                "status": "unavailable",
                "error_code": "backend_unavailable",
                "truncated": False,
                "data": None,
            },
        )
        with self.assertLogs("mcp_server.middleware", level="WARNING") as captured:
            await self.middleware(ctx, AsyncMock(return_value=unavailable))
        self.assertEqual(captured.records[0].levelno, logging.WARNING)
        self.assertEqual(captured.records[0].fields["outcome"], "unavailable")
        self.assertEqual(
            captured.records[0].fields["error_code"], "backend_unavailable"
        )

    async def test_logs_tool_error_result_at_warning(self) -> None:
        ctx = SimpleNamespace(
            method="tools/call",
            params={"name": "me", "arguments": {}},
        )
        tool_error = {
            "isError": True,
            "content": [{"type": "text", "text": "Please log in to Aftercart."}],
        }

        with self.assertLogs("mcp_server.middleware", level="WARNING") as captured:
            await self.middleware(ctx, AsyncMock(return_value=tool_error))

        record = captured.records[0]
        self.assertEqual(record.levelno, logging.WARNING)
        self.assertEqual(record.fields["tool"], "me")
        self.assertEqual(record.fields["outcome"], "tool_error")

    async def test_logs_unexpected_exception_without_leaking_message_and_reraises(
        self,
    ) -> None:
        ctx = SimpleNamespace(method="tools/call", params=None)
        call_next = AsyncMock(side_effect=RuntimeError("Bearer secret-token-value"))

        with self.assertLogs("mcp_server.middleware", level="ERROR") as captured:
            with self.assertRaises(RuntimeError):
                await self.middleware(ctx, call_next)

        record = captured.records[0]
        self.assertEqual(record.levelno, logging.ERROR)
        self.assertIsNone(record.exc_info)
        self.assertEqual(record.fields["tool"], "unknown")
        self.assertEqual(record.fields["outcome"], "error")
        self.assertEqual(record.fields["error_type"], "RuntimeError")
        self.assertNotIn("secret-token-value", json.dumps(record.fields))

    def test_server_registers_tool_logging_middleware(self) -> None:
        server = create_server(Mock(), "postgresql://example/policy")
        self.assertTrue(
            any(
                isinstance(middleware, ToolLoggingMiddleware)
                for middleware in server.middleware
            )
        )
