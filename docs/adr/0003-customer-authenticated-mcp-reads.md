# ADR 0003: Use customer-authenticated order reads for MCP

- **Status:** Accepted (MCP server implemented; FastAPI planner pending).
- **Date:** 2026-12-18 (updated 2026-12-22).
- **Supersedes:** [ADR 0001](0001-api-boundary-for-future-mcp.md) for order-read authentication.

## Context

The MCP order tools need facts for one signed-in customer.
FastAPI already verifies Cognito customer access tokens and checks order ownership.
The separate internal routes required another Cognito client and a signed customer delegation.
That setup added a second authentication flow for the same customer-owned reads.

## Decision

Use customer-authenticated `/api/v1/orders` routes for MCP order tools.
Add `/api/v1/orders/{order_id}/facts` beside the existing order and shipment routes.
Forward the customer access token through trusted MCP request context.
Keep the token outside model-visible arguments and results.
FastAPI verifies the token and checks ownership on every read.
An order owned by another customer returns the same `404` as an absent order.

Run the MCP server as a separate Streamable HTTP process (`mcp_server/`) on the
official Python `mcp` v2 SDK (`MCPServer`):

- Forward the customer's Cognito bearer token per request via `BackendClient`;
  reject missing or invalid tokens with fail-closed `ToolError`s and keep no
  global customer state.
- Run `search_policy` against PostgreSQL using a dedicated, read-only policy
  database role (`aftercart_policy_reader`) with `SELECT` restricted to
  `policy_versions`, `policy_documents`, and `policy_passages`.
- Return a standardized `ToolOutcome` envelope (`ok`, `not_found`, `unavailable`)
  with explicit `ToolErrorCode` values and bounded UTF-8 serialized output sizes
  across all tools so callers distinguish missing orders from unavailable
  dependencies without parsing error text.
- Mount `CorrelationIdMiddleware` (`X-Correlation-ID`) on `streamable_http_app()`,
  forward the active correlation ID to FastAPI on every outbound backend request,
  and emit structured per-tool outcome, duration, and policy-version logs via
  `ToolLoggingMiddleware` without logging tokens, search text, or passage bodies.

```mermaid
flowchart LR
    Customer[Customer request] -->|Access token and X-Correlation-ID| API[FastAPI planner]
    API -->|Trusted request context| MCP[MCP server]
    MCP -->|Customer bearer token and X-Correlation-ID| Orders[FastAPI order routes]
    MCP -->|Read-only policy role| Policy[(Published policy passages)]
    Orders -->|Owned facts| MCP
```

## Consequences

- The MCP server still runs as a separate process.
- The MCP server does not read operational tables directly.
- Internal `/internal/v1` order routes and M2M delegation code have been removed.
- The UI does not need to call the facts route.
- Any client with a valid customer token can call that route.
- FastAPI must return only reviewed customer-safe fields.
- The MCP HTTP endpoint needs access control before deployment beyond localhost.
- Unit tests cover missing tokens, cross-customer order IDs, typed tool outcomes,
  bounded pagination/output sizes, correlation ID forwarding, and safe structured
  tool logging.
