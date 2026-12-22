import logging
from datetime import UTC, datetime
from uuid import UUID

from asyncpg import PostgresError
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, ValidationError
from tortoise.backends.base.client import BaseDBAsyncClient
from tortoise.exceptions import DBConnectionError, OperationalError

from app.db.models.policy_versions import PolicyType
from app.db.repository.policy import PolicyRepository
from mcp_server.schemas import (
    MAX_POLICY_LIMIT,
    MAX_POLICY_QUERY_CHARS,
    MAX_POLICY_TEXT_CHARS,
    MAX_TOOL_OUTPUT_BYTES,
    ToolErrorCode,
    ToolOutcome,
    serialized_byte_size,
    truncate_text,
)

logger = logging.getLogger(__name__)


class PolicyMatch(BaseModel):
    id: UUID
    document_id: UUID
    policy_version_id: UUID
    policy_type: PolicyType
    version: str
    title: str
    source: str
    heading_path: list[str]
    block_type: str
    text: str
    start_line: int
    end_line: int


class PolicySearchResponse(BaseModel):
    items: list[PolicyMatch]


def bound_policy_search(
    matches: list[PolicyMatch],
    *,
    max_bytes: int = MAX_TOOL_OUTPUT_BYTES,
    max_text_chars: int = MAX_POLICY_TEXT_CHARS,
) -> ToolOutcome[PolicySearchResponse]:
    trimmed_matches: list[PolicyMatch] = []
    truncated = False
    for match in matches:
        text, was_truncated = truncate_text(match.text, max_chars=max_text_chars)
        if was_truncated:
            truncated = True
            match = match.model_copy(update={"text": text})
        trimmed_matches.append(match)

    full = ToolOutcome[PolicySearchResponse].ok(
        PolicySearchResponse(items=trimmed_matches),
        truncated=truncated,
    )
    if serialized_byte_size(full) <= max_bytes:
        return full

    kept: list[PolicyMatch] = []
    for match in trimmed_matches:
        candidate_items = [*kept, match]
        candidate = ToolOutcome[PolicySearchResponse].ok(
            PolicySearchResponse(items=candidate_items),
            truncated=True,
        )
        if serialized_byte_size(candidate) > max_bytes:
            break
        kept = candidate_items

    if trimmed_matches and not kept:
        return ToolOutcome[PolicySearchResponse].unavailable(
            ToolErrorCode.RESPONSE_TOO_LARGE,
            "Policy search response exceeded the maximum allowed size.",
        )

    return ToolOutcome[PolicySearchResponse].ok(
        PolicySearchResponse(items=kept),
        truncated=True,
    )


async def search_policy(
    database: BaseDBAsyncClient,
    query: str,
    policy_type: PolicyType | None = None,
    limit: int = 5,
) -> ToolOutcome[PolicySearchResponse]:
    query = query.strip()
    if not query or len(query) > MAX_POLICY_QUERY_CHARS:
        raise ToolError(
            f"Search query must contain 1 to {MAX_POLICY_QUERY_CHARS} characters."
        )
    if not 1 <= limit <= MAX_POLICY_LIMIT:
        raise ToolError(f"Search limit must be between 1 and {MAX_POLICY_LIMIT}.")

    try:
        rows = await PolicyRepository.search_passages(
            query=query,
            now=datetime.now(UTC),
            policy_type=policy_type,
            limit=limit,
            using_db=database,
        )
        matches = [PolicyMatch.model_validate(row) for row in rows]
        return bound_policy_search(matches)
    except (
        DBConnectionError,
        OperationalError,
        PostgresError,
        TimeoutError,
        ValidationError,
    ) as exc:
        logger.error("Policy search failed: %s", type(exc).__name__)
        return ToolOutcome.unavailable(
            ToolErrorCode.POLICY_SEARCH_UNAVAILABLE,
            "Policy search is unavailable.",
        )
