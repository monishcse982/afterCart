from enum import StrEnum
from typing import Self

from pydantic import BaseModel, model_validator

from app.api.schemas.common import Page

MAX_TOOL_OUTPUT_BYTES = 32_768
MAX_PAGE_LIMIT = 50
MAX_POLICY_QUERY_CHARS = 200
MAX_POLICY_LIMIT = 20
MAX_POLICY_TEXT_CHARS = 4_000
TRUNCATION_SUFFIX = "... [truncated]"


class ToolOutcomeStatus(StrEnum):
    OK = "ok"
    NOT_FOUND = "not_found"
    UNAVAILABLE = "unavailable"


class ToolErrorCode(StrEnum):
    ORDER_NOT_FOUND = "order_not_found"
    BACKEND_UNAVAILABLE = "backend_unavailable"
    POLICY_SEARCH_UNAVAILABLE = "policy_search_unavailable"
    RESPONSE_TOO_LARGE = "response_too_large"


class ToolOutcome[DataT: BaseModel](BaseModel):
    status: ToolOutcomeStatus
    data: DataT | None = None
    error_code: ToolErrorCode | None = None
    message: str | None = None
    truncated: bool = False

    @model_validator(mode="after")
    def validate_outcome_shape(self) -> Self:
        if self.status == ToolOutcomeStatus.OK:
            if self.data is None:
                raise ValueError("ok outcome must include data")
            if self.error_code is not None:
                raise ValueError("ok outcome must not include error_code")
        else:
            if self.data is not None:
                raise ValueError("non-ok outcome must not include data")
            if self.error_code is None:
                raise ValueError("non-ok outcome must include error_code")
            if not self.message:
                raise ValueError("non-ok outcome must include message")
            if self.truncated:
                raise ValueError("non-ok outcome cannot be truncated")
        return self

    @classmethod
    def ok(cls, data: DataT, *, truncated: bool = False) -> Self:
        return cls(status=ToolOutcomeStatus.OK, data=data, truncated=truncated)

    @classmethod
    def not_found(cls, error_code: ToolErrorCode, message: str) -> Self:
        return cls(
            status=ToolOutcomeStatus.NOT_FOUND,
            error_code=error_code,
            message=message,
        )

    @classmethod
    def unavailable(cls, error_code: ToolErrorCode, message: str) -> Self:
        return cls(
            status=ToolOutcomeStatus.UNAVAILABLE,
            error_code=error_code,
            message=message,
        )


def serialized_byte_size(model: BaseModel) -> int:
    return len(model.model_dump_json().encode("utf-8"))


def truncate_text(
    text: str, *, max_chars: int = MAX_POLICY_TEXT_CHARS
) -> tuple[str, bool]:
    if len(text) <= max_chars:
        return text, False
    if max_chars <= len(TRUNCATION_SUFFIX):
        return text[:max_chars], True
    prefix_len = max_chars - len(TRUNCATION_SUFFIX)
    return f"{text[:prefix_len]}{TRUNCATION_SUFFIX}", True


def bound_single_outcome[DataT: BaseModel](
    data: DataT,
    *,
    max_bytes: int = MAX_TOOL_OUTPUT_BYTES,
) -> ToolOutcome[DataT]:
    outcome: ToolOutcome[DataT] = ToolOutcome[DataT].ok(data)
    if serialized_byte_size(outcome) > max_bytes:
        return ToolOutcome[DataT].unavailable(
            ToolErrorCode.RESPONSE_TOO_LARGE,
            "Tool response exceeded the maximum allowed size.",
        )
    return outcome


def bound_page_outcome[ItemT: BaseModel](
    page: Page[ItemT],
    *,
    max_bytes: int = MAX_TOOL_OUTPUT_BYTES,
) -> ToolOutcome[Page[ItemT]]:
    full: ToolOutcome[Page[ItemT]] = ToolOutcome[Page[ItemT]].ok(page)
    if serialized_byte_size(full) <= max_bytes:
        return full

    kept: list[ItemT] = []
    for item in page.items:
        candidate_items = [*kept, item]
        candidate_page = page.model_copy(
            update={
                "items": candidate_items,
                "has_more": (page.offset + len(candidate_items) < page.total)
                or page.has_more,
            }
        )
        candidate: ToolOutcome[Page[ItemT]] = ToolOutcome[Page[ItemT]].ok(
            candidate_page, truncated=True
        )
        if serialized_byte_size(candidate) > max_bytes:
            break
        kept = candidate_items

    if page.items and not kept:
        return ToolOutcome[Page[ItemT]].unavailable(
            ToolErrorCode.RESPONSE_TOO_LARGE,
            "Tool response exceeded the maximum allowed size.",
        )

    trimmed_page = page.model_copy(
        update={
            "items": kept,
            "has_more": (page.offset + len(kept) < page.total) or page.has_more,
        }
    )
    return ToolOutcome[Page[ItemT]].ok(trimmed_page, truncated=True)
