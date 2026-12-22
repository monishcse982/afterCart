"""Policy search uses the MCP database connection and returns citation fields."""

import unittest
from asyncio import run
from datetime import UTC, datetime
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

from mcp.server.mcpserver.exceptions import ToolError
from tortoise.exceptions import OperationalError

from app.db.models.policy_versions import PolicyType
from app.db.repository.policy import PolicyRepository
from mcp_server.schemas import (
    TRUNCATION_SUFFIX,
    ToolErrorCode,
    ToolOutcome,
    ToolOutcomeStatus,
    serialized_byte_size,
)
from mcp_server.server import create_server
from mcp_server.tools.policy import (
    PolicyMatch,
    PolicySearchResponse,
    bound_policy_search,
    search_policy,
)


def _sample_policy_row(
    text: str = "A delivered item qualifies for a return request through 30 days.",
) -> dict:
    return {
        "id": uuid4(),
        "document_id": uuid4(),
        "policy_version_id": uuid4(),
        "policy_type": "return",
        "version": "AFTER_CART_DECEMBER",
        "title": "Returns and item review",
        "source": "aftercart/policies/returns",
        "heading_path": ["Returns and item review", "Return window"],
        "block_type": "paragraph",
        "text": text,
        "start_line": 8,
        "end_line": 10,
    }


class PolicySearchTests(unittest.IsolatedAsyncioTestCase):
    async def test_repository_uses_injected_connection(self) -> None:
        database = Mock(
            execute_query=AsyncMock(
                return_value=(0, [{"heading_path": '["Returns", "Return window"]'}])
            )
        )
        now = datetime.now(UTC)

        result = await PolicyRepository.search_passages(
            "return window", now, PolicyType.RETURN, 5, using_db=database
        )

        self.assertEqual(result[0]["heading_path"], ["Returns", "Return window"])
        query, params = database.execute_query.await_args.args
        self.assertIn("v.is_published", query)
        self.assertIn("v.effective_from <= $2", query)
        self.assertEqual(params, ["return window", now, "return", 5])

    async def test_tool_returns_source_and_version(self) -> None:
        row = _sample_policy_row()
        database = Mock()
        with patch(
            "mcp_server.tools.policy.PolicyRepository.search_passages",
            new_callable=AsyncMock,
            return_value=[row],
        ) as search:
            outcome = await search_policy(
                database, "  return window  ", PolicyType.RETURN, 5
            )

        self.assertEqual(outcome.status, ToolOutcomeStatus.OK)
        self.assertFalse(outcome.truncated)
        self.assertIsNotNone(outcome.data)
        assert outcome.data is not None
        self.assertEqual(outcome.data.items[0].source, row["source"])
        self.assertEqual(outcome.data.items[0].version, row["version"])
        self.assertEqual(
            (outcome.data.items[0].start_line, outcome.data.items[0].end_line), (8, 10)
        )
        self.assertIs(search.await_args.kwargs["using_db"], database)
        self.assertEqual(search.await_args.kwargs["query"], "return window")
        self.assertEqual(search.await_args.kwargs["now"].tzinfo, UTC)

    async def test_empty_matches_return_ok_with_empty_items(self) -> None:
        with patch(
            "mcp_server.tools.policy.PolicyRepository.search_passages",
            new_callable=AsyncMock,
            return_value=[],
        ):
            outcome = await search_policy(Mock(), "unmatched phrase")

        self.assertEqual(outcome.status, ToolOutcomeStatus.OK)
        self.assertFalse(outcome.truncated)
        assert outcome.data is not None
        self.assertEqual(outcome.data.items, [])

    async def test_invalid_input_does_not_query_database(self) -> None:
        database = Mock()
        with patch(
            "mcp_server.tools.policy.PolicyRepository.search_passages",
            new_callable=AsyncMock,
        ) as search:
            for query, limit in ((" ", 5), ("x" * 201, 5), ("return", 21)):
                with self.subTest(query=query[:10], limit=limit):
                    with self.assertRaises(ToolError):
                        await search_policy(database, query, limit=limit)
        search.assert_not_awaited()

    async def test_database_failure_returns_unavailable_outcome(self) -> None:
        for failure in (TimeoutError(), OperationalError("permission denied")):
            with (
                self.subTest(failure=type(failure).__name__),
                patch(
                    "mcp_server.tools.policy.PolicyRepository.search_passages",
                    new_callable=AsyncMock,
                    side_effect=failure,
                ),
            ):
                outcome = await search_policy(Mock(), "return window")
                self.assertEqual(outcome.status, ToolOutcomeStatus.UNAVAILABLE)
                self.assertEqual(
                    outcome.error_code, ToolErrorCode.POLICY_SEARCH_UNAVAILABLE
                )
                self.assertIsNone(outcome.data)


class PolicyOutputBoundingTests(unittest.TestCase):
    def test_truncates_long_passage_text(self) -> None:
        match = PolicyMatch.model_validate(_sample_policy_row(text="x" * 200))

        outcome = bound_policy_search([match], max_text_chars=50)

        self.assertEqual(outcome.status, ToolOutcomeStatus.OK)
        self.assertTrue(outcome.truncated)
        assert outcome.data is not None
        self.assertEqual(len(outcome.data.items[0].text), 50)
        self.assertTrue(outcome.data.items[0].text.endswith(TRUNCATION_SUFFIX))

    def test_drops_trailing_matches_to_fit_byte_budget(self) -> None:
        matches = [
            PolicyMatch.model_validate(_sample_policy_row(text=f"Match {index} body."))
            for index in range(4)
        ]
        one_match_bytes = serialized_byte_size(
            ToolOutcome[PolicySearchResponse].ok(
                PolicySearchResponse(items=matches[:1]), truncated=True
            )
        )

        outcome = bound_policy_search(matches, max_bytes=one_match_bytes + 40)

        self.assertEqual(outcome.status, ToolOutcomeStatus.OK)
        self.assertTrue(outcome.truncated)
        assert outcome.data is not None
        self.assertEqual(len(outcome.data.items), 1)
        self.assertEqual(outcome.data.items[0].text, "Match 0 body.")
        self.assertLessEqual(serialized_byte_size(outcome), one_match_bytes + 40)

    def test_returns_unavailable_when_first_match_exceeds_byte_budget(self) -> None:
        match = PolicyMatch.model_validate(_sample_policy_row())

        outcome = bound_policy_search([match], max_bytes=64)

        self.assertEqual(outcome.status, ToolOutcomeStatus.UNAVAILABLE)
        self.assertEqual(outcome.error_code, ToolErrorCode.RESPONSE_TOO_LARGE)
        self.assertIsNone(outcome.data)


class PolicyToolDiscoveryTests(unittest.TestCase):
    def test_discovery_exposes_bounded_search_inputs_and_outcome_schema(self) -> None:
        tools = run(create_server(Mock(), "postgresql://example/policy").list_tools())
        tool = next(tool for tool in tools if tool.name == "search_policy")

        self.assertEqual(
            set(tool.input_schema["properties"]),
            {
                "query",
                "policy_type",
                "limit",
            },
        )
        self.assertEqual(tool.input_schema["required"], ["query"])
        self.assertEqual(tool.input_schema["properties"]["limit"]["maximum"], 20)
        policy_type = tool.input_schema["properties"]["policy_type"]
        self.assertEqual(policy_type["default"], "all")
        self.assertEqual(
            policy_type["enum"], ["all", "return", "damaged_item", "cancellation"]
        )
        self.assertIsNotNone(tool.output_schema)
        assert tool.output_schema is not None
        self.assertEqual(
            set(tool.output_schema["properties"]),
            {"status", "data", "error_code", "message", "truncated"},
        )
        self.assertTrue(tool.annotations.read_only_hint)
