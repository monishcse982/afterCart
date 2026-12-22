import logging
import time
from collections.abc import Mapping
from typing import Any

from mcp.server.context import (
    CallNext,
    HandlerResult,
    ServerMiddleware,
    ServerRequestContext,
)
from mcp.types import CallToolResult

logger = logging.getLogger(__name__)


def _extract_tool_name(params: Mapping[str, Any] | None) -> str:
    if isinstance(params, Mapping):
        name = params.get("name")
        if isinstance(name, str) and name:
            return name
    return "unknown"


def _extract_outcome_fields(tool_name: str, result: HandlerResult) -> dict[str, Any]:
    if isinstance(result, CallToolResult):
        is_error = result.is_error is True
        structured = result.structured_content
    elif isinstance(result, Mapping):
        is_error = result.get("isError") is True
        structured = result.get("structuredContent")
    else:
        return {"outcome": "unknown"}

    if is_error:
        return {"outcome": "tool_error"}

    if not isinstance(structured, Mapping):
        return {"outcome": "ok"}

    status = structured.get("status")
    outcome = status if isinstance(status, str) and status else "ok"
    fields: dict[str, Any] = {
        "outcome": outcome,
        "error_code": structured.get("error_code"),
        "truncated": structured.get("truncated"),
    }

    data = structured.get("data")
    if outcome == "ok" and isinstance(data, Mapping):
        items = data.get("items")
        if isinstance(items, list):
            fields["result_count"] = len(items)
            if tool_name == "search_policy":
                versions = sorted(
                    {
                        item["version"]
                        for item in items
                        if isinstance(item, Mapping)
                        and isinstance(item.get("version"), str)
                    }
                )
                fields["policy_versions"] = versions
        has_more = data.get("has_more")
        if isinstance(has_more, bool):
            fields["has_more"] = has_more

    return fields


class ToolLoggingMiddleware(ServerMiddleware[Any]):
    async def __call__(
        self, ctx: ServerRequestContext[Any, Any], call_next: CallNext
    ) -> HandlerResult:
        if ctx.method != "tools/call":
            return await call_next(ctx)

        tool_name = _extract_tool_name(ctx.params)
        started = time.perf_counter()
        try:
            result = await call_next(ctx)
        except Exception as ex:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            logger.error(
                "MCP tool call failed",
                extra={
                    "fields": {
                        "tool": tool_name,
                        "outcome": "error",
                        "error_type": type(ex).__name__,
                        "duration_ms": duration_ms,
                    }
                },
            )
            raise

        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        outcome_fields = _extract_outcome_fields(tool_name, result)
        fields = {
            "tool": tool_name,
            **outcome_fields,
            "duration_ms": duration_ms,
        }
        level = (
            logging.WARNING
            if outcome_fields.get("outcome") in {"unavailable", "tool_error"}
            else logging.INFO
        )
        logger.log(level, "MCP tool call completed", extra={"fields": fields})
        return result
