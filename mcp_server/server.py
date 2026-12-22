from collections.abc import AsyncGenerator, Iterable
from contextlib import asynccontextmanager
from types import ModuleType
from typing import Literal
from uuid import UUID

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.types import ToolAnnotations
from pydantic import Field
from tortoise import Tortoise
from tortoise.backends.base.client import BaseDBAsyncClient

from app.api.schemas.common import Page
from app.api.schemas.customer import CustomerResponse
from app.api.schemas.order import (
    OrderDetail,
    OrderFacts,
    OrderSummary,
    ShipmentEventResponse,
)
from app.core.config import tortoise_database_url
from app.db.models.policy_versions import PolicyType
from mcp_server.backend import BackendClient
from mcp_server.middleware import ToolLoggingMiddleware
from mcp_server.schemas import (
    MAX_PAGE_LIMIT,
    MAX_POLICY_LIMIT,
    MAX_POLICY_QUERY_CHARS,
    ToolOutcome,
)
from mcp_server.tools import customer, order, policy
from mcp_server.tools.policy import PolicySearchResponse


@asynccontextmanager
async def database_lifespan(
    _server: MCPServer, database_url: str
) -> AsyncGenerator[BaseDBAsyncClient]:
    modules: dict[str, Iterable[str | ModuleType]] = {"models": ["app.db.models"]}
    await Tortoise.init(
        db_url=tortoise_database_url(database_url),
        modules=modules,
        use_tz=True,
        timezone="UTC",
    )
    try:
        database = Tortoise.get_connection("default")
        await database.execute_query("SELECT 1")
        yield database
    finally:
        await Tortoise.close_connections()


def create_server(
    backend_client: BackendClient, database_url: str
) -> MCPServer[BaseDBAsyncClient]:
    @asynccontextmanager
    async def lifespan(mcp_server: MCPServer) -> AsyncGenerator[BaseDBAsyncClient]:
        async with database_lifespan(mcp_server, database_url) as database:
            yield database

    server = MCPServer(
        name="AfterCart",
        title="After Cart MCP server",
        version="0.0.1",
        lifespan=lifespan,
        middleware=[ToolLoggingMiddleware()],
    )

    @server.tool(
        title="Get my profile",
        description=(
            "Get the current customer's profile from Aftercart. The backend may "
            "create the profile on first access. Requires a Cognito access token."
        ),
        annotations=ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        ),
    )
    def me(ctx: Context) -> ToolOutcome[CustomerResponse]:
        return customer.me(ctx, backend_client)

    @server.tool(
        title="Get my orders",
        description="Get my orders from Aftercart. Requires a Cognito access token.",
        annotations=ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        ),
    )
    def get_orders(
        ctx: Context,
        limit: int = Field(default=20, ge=1, le=MAX_PAGE_LIMIT),
        offset: int = Field(default=0, ge=0),
    ) -> ToolOutcome[Page[OrderSummary]]:
        return order.get_orders(ctx, backend_client, limit=limit, offset=offset)

    @server.tool(
        title="Get my order",
        description=(
            "Get details of one owned order by ID. Requires a Cognito access token."
        ),
        annotations=ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        ),
    )
    def get_order(order_id: UUID, ctx: Context) -> ToolOutcome[OrderDetail]:
        return order.get_order(ctx, order_id, backend_client)

    @server.tool(
        title="Get order facts",
        description=(
            "Get an owned order, its items, and its latest shipment event by order ID. "
            "Use these recorded facts to answer order status or item questions."
        ),
        annotations=ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        ),
    )
    def get_order_facts(order_id: UUID, ctx: Context) -> ToolOutcome[OrderFacts]:
        return order.get_order_facts(
            ctx=ctx, order_id=order_id, backend_client=backend_client
        )

    @server.tool(
        title="Get shipment events",
        description=(
            "Get a page of recorded shipment events for an owned order by order ID. "
            "Return events in stable order with paging metadata."
        ),
        annotations=ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        ),
    )
    def get_shipment_events(
        order_id: UUID,
        ctx: Context,
        limit: int = Field(default=20, ge=1, le=MAX_PAGE_LIMIT),
        offset: int = Field(default=0, ge=0),
    ) -> ToolOutcome[Page[ShipmentEventResponse]]:
        return order.get_shipment_events(
            ctx=ctx,
            order_id=order_id,
            backend_client=backend_client,
            limit=limit,
            offset=offset,
        )

    @server.tool(
        title="Search policies",
        description=(
            "Search effective, published Aftercart policy passages. Return policy "
            "version, source, heading, and line numbers for each match. Choose "
            "'all' to search every policy type."
        ),
        annotations=ToolAnnotations(
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        ),
    )
    async def search_policy(
        ctx: Context[BaseDBAsyncClient],
        query: str = Field(min_length=1, max_length=MAX_POLICY_QUERY_CHARS),
        policy_type: Literal["all", "return", "damaged_item", "cancellation"] = Field(
            default="all",
            description="Choose 'all' or one policy type to filter the results.",
        ),
        limit: int = Field(default=5, ge=1, le=MAX_POLICY_LIMIT),
    ) -> ToolOutcome[PolicySearchResponse]:
        return await policy.search_policy(
            ctx.request_context.lifespan_context,
            query=query,
            policy_type=None if policy_type == "all" else PolicyType(policy_type),
            limit=limit,
        )

    return server
