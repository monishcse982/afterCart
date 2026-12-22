import logging
from collections.abc import Mapping

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError

logger = logging.getLogger(__name__)


def authenticate_mcp_call(ctx: Context) -> str:
    headers: Mapping[str, str] = ctx.headers or {}
    authorization = next(
        (value for name, value in headers.items() if name.lower() == "authorization"),
        None,
    )
    if not authorization or len(authorization.split()) != 2:
        raise ToolError("Please log in to Aftercart.")
    scheme, token = authorization.split()
    if scheme.lower() != "bearer" or not token:
        raise ToolError("Please log in to Aftercart.")
    return token
