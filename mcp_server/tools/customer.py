import logging

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError

from app.api.schemas.customer import CustomerResponse
from mcp_server.backend import BackendAuthenticationError, BackendClient, BackendError
from mcp_server.schemas import (
    ToolErrorCode,
    ToolOutcome,
    bound_single_outcome,
)
from mcp_server.tools.auth import authenticate_mcp_call

logger = logging.getLogger(__name__)


def _get_customer(backend_client: BackendClient, token: str) -> CustomerResponse:
    return backend_client.request(
        "GET",
        "/api/v1/me",
        CustomerResponse,
        headers={"Authorization": f"Bearer {token}"},
    )


def me(ctx: Context, backend_client: BackendClient) -> ToolOutcome[CustomerResponse]:
    token = authenticate_mcp_call(ctx)
    try:
        return bound_single_outcome(_get_customer(backend_client, token))
    except BackendAuthenticationError as exc:
        raise ToolError("Customer authentication failed.") from exc
    except BackendError as exc:
        logger.error("Customer API call failed: %s", exc)
        return ToolOutcome.unavailable(
            ToolErrorCode.BACKEND_UNAVAILABLE,
            "Customer service is unavailable.",
        )
