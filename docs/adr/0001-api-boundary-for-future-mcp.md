# ADR 0001: Keep the API as the authority for MCP order access

- **Status:** Superseded by [ADR 0003](0003-customer-authenticated-mcp-reads.md) for order-read authentication.
- **Date:** 2026-12-14
- **Scope:** Customer APIs, internal order reads, and future MCP tools.

## Context

Aftercart uses FastAPI for customer identity, order ownership, eligibility, and actions.
The future planner will call an MCP server for order facts and policy knowledge.
The MCP server will need customer-specific facts without direct access to order tables.
The UI will call FastAPI, not the MCP server.

The project deliberately includes a separate MCP service.
That service demonstrates a real tool boundary and adds a network hop.

## Decision

Keep FastAPI as the authority for operational data and actions.
Expose narrow, read-only internal REST routes for MCP order tools.
Use the same ownership-aware services behind public and internal order routes.
Keep policy search in the MCP service's read-only knowledge store.
Keep previews, confirmations, and all writes in FastAPI.

```mermaid
flowchart LR
    UI[Customer UI] -->|Customer REST request| API[FastAPI]
    API -->|Verified customer context| Planner[Planner]
    Planner -->|MCP tool call| MCP[MCP service]
    MCP -->|Authenticated internal REST| API
    MCP -->|Read-only policy search| KB[(Policy index)]
    API -->|Owned data and actions| DB[(Operational tables)]
```

### Public API contract

- Use `/api/v1` for customer routes.
- Verify Cognito access tokens before resolving a customer.
- Derive identity from verified issuer and subject claims.
- Scope every order, preview, and action request to that customer.
- Return the same `404` for absent and other-customer resources.
- Return bounded Pydantic response models.
- Use `limit`, `offset`, and stable ordering for collections.
- Use explicit preview confirmation and an `Idempotency-Key` for actions.

The [API specification](../API_SPEC.md) defines detailed request and response shapes.

### Internal order contract

The current internal routes are:

- `GET /internal/v1/orders/{order_id}/facts`
- `GET /internal/v1/orders/{order_id}/shipment-events`

Authenticate the caller with a separate Cognito machine-to-machine access token.
Require the configured internal scope.
Require a short-lived, signed customer delegation from FastAPI.
Issue delegation only after FastAPI verifies the customer identity.
Do not accept a model-supplied customer ID as proof of identity.
Recheck customer and order ownership inside the internal service.

The current delegation token lasts at most 60 seconds.
Internal routes fail closed until their service credentials are configured.
The future planner-to-MCP path must pass delegation without exposing it to the model.
External MCP clients need a separate authorization design before they can use customer tools.

### Knowledge and action boundaries

Give the MCP knowledge service read-only access to published policy passages.
Do not give that database role access to customer, order, or action tables.
Return policy type, version, source, and location with each passage.
Treat tool results as evidence, not as permission to act.
Run eligibility and confirmation through FastAPI's deterministic business services.

## Why this design

Shared services keep public and internal ownership checks aligned.
Narrow internal responses limit data exposed to the MCP service.
The separate service demonstrates MCP without giving the model database authority.
The extra REST call adds latency and another failure point.
This cost is intentional for this portfolio project.

## Alternatives considered

| Option | Decision | Reason |
| --- | --- | --- |
| Let MCP query order tables | Reject | It would duplicate ownership rules and expand database access. |
| Call business services directly from the planner | Defer | It is simpler, but it would skip the required MCP boundary. |
| Put confirmations in MCP tools | Defer | The current REST contract already owns explicit confirmation and idempotency. |

## Consequences and implementation checks

1. **Configure** the internal Cognito client, scope, and delegation secret.
2. **Connect** the future planner to MCP with a pinned, supported protocol version.
3. **Propagate** request and trace context across the MCP and REST hops.
4. **Set** timeouts and bounded retries on read-only calls.
5. **Verify** matching public and internal facts for one authorized customer.
6. **Verify** that another customer's order returns `404` through both paths.
7. **Verify** that the MCP database role cannot read operational tables.
8. **Keep** unavailable tool results distinct from empty or negative facts.

The MCP server and planner are not implemented yet.
The existing internal routes and auth dependency provide the first API boundary.

## References

- [Aftercart API specification](../API_SPEC.md)
- [Aftercart component design](../STACK.md)
- [MCP transport specification](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)
