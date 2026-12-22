import logging
from uuid import UUID

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError

from app.api.schemas.common import Page
from app.api.schemas.order import (
    OrderDetail,
    OrderFacts,
    OrderSummary,
    ShipmentEventResponse,
)
from mcp_server.backend import (
    BackendAuthenticationError,
    BackendClient,
    BackendError,
    BackendNotFoundError,
)
from mcp_server.schemas import (
    MAX_PAGE_LIMIT,
    ToolErrorCode,
    ToolOutcome,
    bound_page_outcome,
    bound_single_outcome,
)
from mcp_server.tools.auth import authenticate_mcp_call

logger = logging.getLogger(__name__)


def _validate_page_bounds(limit: int, offset: int) -> None:
    if not 1 <= limit <= MAX_PAGE_LIMIT:
        raise ToolError(f"Page limit must be between 1 and {MAX_PAGE_LIMIT}.")
    if offset < 0:
        raise ToolError("Page offset must be 0 or greater.")


def _get_orders(
    backend_client: BackendClient, limit: int, offset: int, token: str
) -> Page[OrderSummary]:
    return backend_client.request(
        "GET",
        "/api/v1/orders",
        Page[OrderSummary],
        headers={"Authorization": f"Bearer {token}"},
        params={"limit": limit, "offset": offset},
    )


def _get_order(
    backend_client: BackendClient, order_id: UUID, token: str
) -> OrderDetail:
    return backend_client.request(
        "GET",
        f"/api/v1/orders/{order_id}",
        OrderDetail,
        headers={"Authorization": f"Bearer {token}"},
    )


def _get_order_facts(
    backend_client: BackendClient, order_id: UUID, token: str
) -> OrderFacts:
    return backend_client.request(
        "GET",
        f"/api/v1/orders/{order_id}/facts",
        OrderFacts,
        headers={"Authorization": f"Bearer {token}"},
    )


def _get_shipment_events(
    backend_client: BackendClient, order_id: UUID, limit: int, offset: int, token: str
) -> Page[ShipmentEventResponse]:
    return backend_client.request(
        "GET",
        f"/api/v1/orders/{order_id}/shipment-events",
        Page[ShipmentEventResponse],
        headers={"Authorization": f"Bearer {token}"},
        params={"limit": limit, "offset": offset},
    )


def get_orders(
    ctx: Context,
    backend_client: BackendClient,
    limit: int = 20,
    offset: int = 0,
) -> ToolOutcome[Page[OrderSummary]]:
    token = authenticate_mcp_call(ctx)
    _validate_page_bounds(limit, offset)
    try:
        return bound_page_outcome(_get_orders(backend_client, limit, offset, token))
    except BackendAuthenticationError as exc:
        raise ToolError("Customer authentication failed.") from exc
    except BackendError as exc:
        logger.error("Orders API call failed: %s", exc)
        return ToolOutcome.unavailable(
            ToolErrorCode.BACKEND_UNAVAILABLE,
            "Orders service is unavailable.",
        )


def get_order(
    ctx: Context, order_id: UUID, backend_client: BackendClient
) -> ToolOutcome[OrderDetail]:
    token = authenticate_mcp_call(ctx)
    try:
        return bound_single_outcome(_get_order(backend_client, order_id, token))
    except BackendAuthenticationError as exc:
        raise ToolError("Customer authentication failed.") from exc
    except BackendNotFoundError:
        return ToolOutcome.not_found(ToolErrorCode.ORDER_NOT_FOUND, "Order not found.")
    except BackendError as exc:
        logger.error("Order API call failed: %s", exc)
        return ToolOutcome.unavailable(
            ToolErrorCode.BACKEND_UNAVAILABLE,
            "Order service is unavailable.",
        )


def get_order_facts(
    ctx: Context, order_id: UUID, backend_client: BackendClient
) -> ToolOutcome[OrderFacts]:
    token = authenticate_mcp_call(ctx)
    try:
        return bound_single_outcome(_get_order_facts(backend_client, order_id, token))
    except BackendAuthenticationError as exc:
        raise ToolError("Customer authentication failed.") from exc
    except BackendNotFoundError:
        return ToolOutcome.not_found(ToolErrorCode.ORDER_NOT_FOUND, "Order not found.")
    except BackendError as exc:
        logger.error("Order API call failed: %s", exc)
        return ToolOutcome.unavailable(
            ToolErrorCode.BACKEND_UNAVAILABLE,
            "Order service is unavailable.",
        )


def get_shipment_events(
    ctx: Context,
    order_id: UUID,
    backend_client: BackendClient,
    limit: int = 20,
    offset: int = 0,
) -> ToolOutcome[Page[ShipmentEventResponse]]:
    token = authenticate_mcp_call(ctx)
    _validate_page_bounds(limit, offset)
    try:
        return bound_page_outcome(
            _get_shipment_events(backend_client, order_id, limit, offset, token)
        )
    except BackendAuthenticationError as exc:
        raise ToolError("Customer authentication failed.") from exc
    except BackendNotFoundError:
        return ToolOutcome.not_found(ToolErrorCode.ORDER_NOT_FOUND, "Order not found.")
    except BackendError as exc:
        logger.error("Order API call failed: %s", exc)
        return ToolOutcome.unavailable(
            ToolErrorCode.BACKEND_UNAVAILABLE,
            "Order service is unavailable.",
        )
