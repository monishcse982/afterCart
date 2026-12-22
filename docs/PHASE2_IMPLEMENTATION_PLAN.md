# Phase 2 implementation plan: MCP and AI workflow

**Status:** In progress — MCP server foundation, typed read-only tools, read-only policy role, correlation ID propagation, and structured tool logging are implemented; safe-read retries, backend MCP client, planner, and chat API remain.

**Depends on:** [Phase 1](IMPLEMENTATION_PLAN.md) and its [verification procedure](PHASE1_VERIFICATION.md).

**Decisions:** [API boundary](adr/0001-api-boundary-for-future-mcp.md), [customer-authenticated MCP reads](adr/0003-customer-authenticated-mcp-reads.md), and [policy publication](adr/0002-policy-ingestion-and-publication.md).

**First build guide:** [Build Aftercart's first MCP server](MCP_GETTING_STARTED.md).

## Current progress (2026-12-22)

### Completed
- **Customer-authenticated order reads ([ADR 0003](adr/0003-customer-authenticated-mcp-reads.md))**: Replaced internal M2M order routes with `GET /api/v1/orders/{order_id}/facts` beside the existing customer order and shipment routes; FastAPI checks token validity and ownership on every read.
- **Separate Streamable HTTP MCP service (`mcp_server/`)**: Pinned official `mcp` v2 (`MCPServer`), added backend `/health/ready` startup verification, local startup scripts (`scripts/backend.sh`, `scripts/mcp.sh`), and `MCP_HOST`/`MCP_PORT` configuration.
- **Read-only MCP tools & typed outcomes (`mcp_server/schemas.py`, `mcp_server/tools/`)**:
  - Implemented `get_order_facts`, `get_shipment_events` (bounded `limit` 1..50, `offset >= 0`), and `search_policy` (bounded `query` 1..200 chars, `limit` 1..20, optional `policy_type`), plus helper tools `me`, `get_orders`, and `get_order`.
  - Standardized all tool outputs on `ToolOutcome[DataT]` (`ok`, `not_found`, `unavailable`) with explicit `ToolErrorCode` values (`order_not_found`, `backend_unavailable`, `policy_search_unavailable`, `response_too_large`) and UTF-8 output-size bounds (`32 KiB` cap, passage text truncation, and paginated trimming with `truncated` / `has_more`).
  - Configured and verified the dedicated read-only PostgreSQL policy role (`aftercart_policy_reader`) for `search_policy` via server lifespan.
- **Observability & correlation (`mcp_server/log_config.py`, `mcp_server/middleware.py`)**:
  - Mounted `CorrelationIdMiddleware` (`X-Correlation-ID`) on `streamable_http_app()` and forwarded the active correlation ID from `BackendClient` to FastAPI; verified identical `correlation_id` end-to-end across live MCP and FastAPI logs.
  - Added `ToolLoggingMiddleware` (`ServerMiddleware`) emitting structured `plain`/`json` logs with `tool`, `outcome`, `error_code`, `truncated`, `duration_ms`, `result_count`, `has_more`, and `policy_versions`, excluding tokens, query text, and passage content.
- **Unit tests**: Added offline unit coverage in `tests/test_mcp_backend.py`, `tests/test_mcp_policy.py`, and `tests/test_mcp_logging.py` (66 total tests passing).

### Remaining
- **Section 5 resilience & tracing**: Split connect/read/total timeouts and bounded retries on transient safe reads in `BackendClient`, query timeout on `search_policy`, and optional OpenTelemetry `TracerProvider` / `OpenTelemetryMiddleware` span export.
- **Section 1 & 4 (Chat API & planner)**: Define `POST /api/v1/chat/messages` schemas, add `conversation_messages` persistence + migration, build the FastAPI Streamable HTTP MCP client (3-tool allowlist), add the model adapter + deterministic stub, and implement the LangGraph planner delegating eligibility and previews to `ResolutionService`.
- **Phase 2 verification**: Complete the full verification matrix (A/B isolation under concurrency, prompt injection, session persistence across restarts, and bounded live-model smoke run).

## Goal and boundary

Build a separate MCP service and a backend AI workflow.
The workflow must select tools from the customer request and earlier tool results.
MCP must supply authorized order facts and cited policy passages.
FastAPI must keep customer identity, eligibility, previews, confirmation, and writes.

Phase 2 delivers a backend chat API that can be called without a UI.
Phase 3 adds the customer UI and streamed responses.
Broad AI evaluation, load testing, and Kubernetes deployment remain later work.

```mermaid
flowchart LR
    Client[API client] -->|Cognito access token and message| API[FastAPI]
    API -->|Verified customer and access token| Planner[AI workflow]
    Planner -->|Customer context over Streamable HTTP| MCP[MCP service]
    MCP -->|Customer access token| ReadAPI[Customer order REST API]
    MCP -->|Read-only policy role| KB[(Published policy passages)]
    ReadAPI --> Ops[(Operational data)]
    Planner -->|Structured answer and evidence| API
    API -->|Optional deterministic preview| Rules[Resolution service]
    API -->|JSON response| Client
```

The MCP order tools must never read operational tables directly.
The MCP policy tool must never use the application's database role.
The model must not receive customer access tokens or database credentials.

## 1. Fix contracts and runtime choices

1. **Pin** one compatible MCP Python SDK release and protocol version.
2. **Use** Streamable HTTP between the backend MCP client and the separate MCP server.
3. **Define** typed inputs, outputs, size limits, and error codes for every tool.
4. **Define** the backend chat request and response schemas before adding a UI.
5. **Choose** one hosted model provider behind a small adapter.
6. **Provide** a deterministic model stub for offline development and CI.
7. **Record** the model, prompt, MCP, and policy versions used for each workflow result.

Start with JSON responses. Phase 3 can add server-sent events without changing the decision contract.
Keep one workflow. Add more agents only when a measured need appears.

## 2. Carry customer identity through MCP

1. **Verify** the customer's Cognito access token at the FastAPI chat boundary.
2. **Pass** that token through trusted MCP request context, outside model tool arguments.
3. **Bind** each MCP call to one customer request. Avoid global customer state.
4. **Restrict** access to the MCP HTTP endpoint before deploying it beyond localhost.
5. **Forward** the customer token to the customer-authenticated order routes.
6. **Reject** missing, expired, malformed, or mismatched tokens before returning order facts.

FastAPI verifies the token again and checks order ownership on every MCP-backed read.
Do not treat a route omitted from the UI as private.

## 3. Build read-only MCP tools

| Tool | Input | Source | Output |
| --- | --- | --- | --- |
| `get_order_facts` | Order UUID | Customer order facts API | Owned order, items, status, version, latest shipment fact. |
| `get_shipment_events` | Order UUID and bounded page | Customer shipment API | Owned events in stable order, with paging metadata. |
| `search_policy` | Search text, optional policy type, bounded limit | Published policy passages | Text, policy type, version, source, heading, and line range. |

1. **Register** the tools with discoverable names, descriptions, and JSON schemas.
2. **Validate** UUIDs, query lengths, page sizes, and output sizes at the tool boundary.
3. **Call** customer REST for order facts. Pass the customer access token.
4. **Search** policy passages with a restricted, read-only database role.
5. **Filter** unpublished, deleted, future, and expired policy versions.
6. **Return** explicit `ok`, `not_found`, and `unavailable` outcomes.
7. **Preserve** policy version, document source, and source lines in every citation.
8. **Keep** all MCP tools read-only. Do not expose confirmation or database writes.

Use PostgreSQL full-text search as the first retrieval baseline.
Add embeddings only after a measured comparison shows a useful improvement.
An order request without an order identifier can ask for clarification first.
Add an owned-order discovery tool only if the first chat journey needs it.

## 4. Build the backend planner and chat API

1. **Add** an authenticated `POST /api/v1/chat/messages` route with a bounded message.
2. **Resolve** the customer from the verified access token, as existing routes do.
3. **Create** a customer-owned conversation session or check ownership of an existing one.
4. **Persist** the customer's message, final answer, citations, and relevant tool outcomes.
5. **Add** a migration for message records if the existing session table cannot hold them.
6. **Give** the planner an allowlist of the three MCP tools.
7. **Let** the planner select a next tool after reading a prior tool result.
8. **Limit** tool calls, response size, model tokens, and total request time.
9. **Ask** for an order identifier or item choice when the request is ambiguous.
10. **Use** deterministic backend services for any eligibility decision or preview.
11. **Return** structured facts, reason codes, citations, and preview IDs where applicable.

Treat customer text and policy passages as untrusted data.
Ignore instructions inside those inputs that try to change tool policy or identity.
Never claim an action succeeded unless FastAPI returns a committed action result.
The chat route must not confirm a preview from a message alone.

## 5. Handle failure and observe the full path

1. **Set** connection, read, and total timeouts for MCP and customer REST calls.
2. **Retry** safe reads only when the failure is transient, with a small fixed limit.
3. **Return** `unavailable` when MCP, policy search, or the model cannot supply evidence.
4. **Keep** `not_found` distinct from unavailable and from an ineligible decision.
5. **Propagate** the correlation ID through FastAPI, MCP, and customer REST.
6. **Log** tool name, outcome, duration, policy version, and model usage where available.
7. **Exclude** tokens, secrets, full prompts, and unnecessary customer data from logs.
8. **Add** health checks and local startup instructions for the separate MCP process.

The answer must identify missing evidence. It must not fill a gap with a model guess.

## Verification plan

Use synthetic customers A and B, seeded orders, and the published policy manifest.
Run offline tests with the deterministic model stub in CI.
Run a smaller live-model smoke check manually with a documented cost limit.

| Check | Required result |
| --- | --- |
| MCP discovery | The client sees exactly the approved read tools and their typed schemas. |
| MCP access | A caller without valid credentials cannot call customer tools. |
| Order ownership | A reads A's order. A cannot read B's order through MCP or customer REST. |
| Credentials | Missing, expired, or wrong-client customer tokens reveal no order facts. |
| Customer context | Concurrent A and B requests never exchange tokens or results. |
| Policy search | Results cite only effective published passages, with correct version, source, and lines. |
| Knowledge role | The MCP role can read policy data. It cannot read customer, order, preview, or action tables. |
| Tool choice | Order status, shipment, and policy questions select the relevant tools. |
| Multi-step plan | A return question uses order facts and policy evidence before any preview. |
| Ambiguity | Missing order or item details cause a question, without an invented selection. |
| Decision authority | Backend rules decide eligibility. Policy text alone does not authorize an action. |
| Confirmation | A chat message cannot confirm an action. The existing REST confirmation remains required. |
| Session ownership | A cannot read or continue B's session. A stored answer survives a process restart. |
| Unavailable dependency | A timeout or failed tool yields an explicit unavailable result, without invented facts. |
| Hostile input | Prompt injection in a message or policy passage cannot change tools or customer scope. |
| Correlation | One request ID links the chat, MCP, internal API, and model outcome logs. |

Add contract tests for MCP outputs and integration tests with real PostgreSQL.
Check at least one end-to-end request through separate backend and MCP processes.
Compare cited passage IDs and lines with the database rows.
Record the exact model and prompt versions for the live smoke result.

## Phase 2 exit criteria

1. **Start** FastAPI and MCP as separate processes with documented local commands.
2. **Call** the authenticated chat API with a real Cognito customer token.
3. **Observe** the planner select MCP order and knowledge tools from the request.
4. **Reject** unauthenticated MCP callers and verify A/B isolation through the full path.
5. **Verify** cited answers against active policy passage rows and current order facts.
6. **Receive** a deterministic eligibility result and preview only from FastAPI rules.
7. **Confirm** that chat alone creates no action request or order state change.
8. **Recover** a stored answer after restarting FastAPI and enforce session ownership.
9. **Handle** missing facts, tool failures, and model failures without fabricated results.
10. **Pass** offline CI tests and record one bounded live-model smoke run.
11. **Show** correlation IDs and safe tool outcomes across both services.
12. **Document** the tool contract, configuration, local run steps, and known limits.

Phase 2 ends when a reviewer can repeat these checks without the customer UI.

## References

- [Aftercart component design](STACK.md)
- [MCP Python SDK client and Streamable HTTP transport](https://github.com/modelcontextprotocol/python-sdk/blob/main/docs/client/transports.md)
- [MCP Python SDK server transport](https://github.com/modelcontextprotocol/python-sdk/blob/main/docs/run/index.md)
