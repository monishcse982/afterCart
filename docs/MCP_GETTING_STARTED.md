# Build Aftercart's first MCP server

This guide explains the first implementation steps.
It contains no application code.
Use the [Phase 2 plan](PHASE2_IMPLEMENTATION_PLAN.md) for the full delivery scope.

## What MCP adds

FastAPI serves customer-facing REST routes.
The MCP server serves tools that a planner can discover and call.
Each tool has a name, description, input schema, and result.
The planner lives in FastAPI and acts as the MCP client.

| Part | Job in Aftercart |
| --- | --- |
| MCP server | Publishes the approved tools from its own process. |
| MCP client | Discovers and calls those tools from the backend. |
| Tool | Performs one bounded lookup with validated inputs. |
| Transport | Carries MCP messages between the client and server. |
| Result | Returns facts or policy evidence to the planner, not directly to the browser. |

```mermaid
flowchart LR
    User[Customer request] --> API[FastAPI]
    API --> Planner[Planner and MCP client]
    Planner -->|MCP tool call| MCP[Separate Python MCP server]
    MCP -->|Owned order reads| Orders[FastAPI customer REST]
    MCP -->|Policy search| Policy[(Read-only policy data)]
    Orders --> Data[(Operational data)]
```

The planner does not need a model while you build the first tools.
Call each tool directly with an MCP client first.
Add model-based tool selection after the contracts work.

## Choose the Python SDK

Use the official `mcp` Python package for the server and test client.
The current v2 API calls its high-level server class `MCPServer`.
Older v1 examples call this class `FastMCP`.
Pin one SDK version in the project lockfile before following examples.

Start with tools. You do not need MCP resources or prompts for these lookups.
Use Streamable HTTP when FastAPI and MCP run as separate processes.
Use a Postman MCP request to test the HTTP connection.
The SDK Inspector is optional. The `mcp dev` command downloads it through `npx`.

Keep the MCP process separate from the FastAPI process.
A top-level `mcp_server/` package can hold its entry point, tools, clients, and schemas.
The directory name is a project choice. The separate process is the important boundary.

## Map current APIs to tools

| Customer question | MCP tool | Backing source | First implementation |
| --- | --- | --- | --- |
| "What is the return window?" | `search_policy` | Published policy passages | Build first. It has no customer order context. |
| "What happened to order X?" | `get_order_facts` | `/api/v1/orders/{order_id}/facts` | Use the customer access token. |
| "Show tracking for order X" | `get_shipment_events` | `/api/v1/orders/{order_id}/shipment-events` | Add after order facts. |
| "What name do you have for me?" | Usually no tool | Verified customer in FastAPI | Pass safe profile data to the planner. |

Do not wrap every public REST route as an MCP tool.
The order routes expect a customer access token.
MCP forwards the verified customer's token outside model-visible arguments.
FastAPI verifies the token again and checks order ownership.
Keeping a route out of the UI does not make it private.
Do not let a model supply a customer UUID as proof of identity.

## Step 1: Learn tool discovery with a local stub

Before using real data, keep this server on localhost.
Do not deploy an unauthenticated stub.

1. **Create** a separate MCP server entry point.
2. **Register** one simple read-only tool that returns fixed, synthetic data.
3. **Describe** its arguments and result with Python types and a clear description.
4. **Start** the server with Streamable HTTP on a different port from FastAPI.
5. **Create** an MCP request in Postman and choose HTTP transport.
6. **Enter** the MCP endpoint URL, ending in `/mcp`.
7. **Load** capabilities and check the tool name and input schema.
8. **Run** the tool and inspect its structured result.
9. **Call** the tool with invalid arguments after adding an input-bearing tool.
10. **Repeat** the call with the SDK client when backend integration begins.

At this point, learn the protocol boundary.
The MCP tool call is not a normal REST `GET` to the MCP server.
Postman sends MCP messages to its `/mcp` endpoint.
The SDK's HTTP runner defaults to port `8000` and path `/mcp`.
If FastAPI already uses that port, stop FastAPI or configure a different MCP port.

## Step 2: Add policy search

Start with policy search because it does not need customer order access.
The MCP endpoint still needs service authentication before it leaves localhost.

1. **Define** a `search_policy` input with query text, optional type, and bounded limit.
2. **Define** a result with passage text, policy type, version, source, and line range.
3. **Create** a dedicated database credential with read access to policy data only.
4. **Connect** the MCP service with that credential.
5. **Reuse** the existing published-and-effective search rules.
6. **Return** a bounded result and a distinct unavailable error for database failure.
7. **Compare** each citation with the matching `policy_passages` row.

`search_policy` now uses the database connection from the MCP server lifespan.
It passes that connection to `PolicyRepository.search_passages` explicitly.
The tool returns source lines and a policy version for each matching passage.
Give `mcp.env` a policy-only read credential before deploying the MCP service.

Create the role in the `after_cart` database with an administrator connection:

```sql
CREATE ROLE aftercart_policy_reader LOGIN PASSWORD '<replace-with-a-strong-password>';
GRANT CONNECT ON DATABASE after_cart TO aftercart_policy_reader;
GRANT USAGE ON SCHEMA public TO aftercart_policy_reader;
GRANT SELECT ON policy_versions, policy_documents, policy_passages
    TO aftercart_policy_reader;
```

Set `DATABASE_URL` in `mcp.env` to a URL for that role.
Keep the backend's `DATABASE_URL` on its existing role.
Verify that the new role can search policy rows and cannot read `orders`.

## Step 3: Complete order-read authentication

The customer access token identifies the caller on both sides of the MCP hop.
FastAPI checks the token and order ownership on each REST request.

1. **Verify** the customer's token before starting the planner.
2. **Pass** the token through trusted MCP request context.
3. **Keep** the token outside model-visible tool arguments and outputs.
4. **Forward** it as a bearer token to the customer order route.
5. **Restrict** access to the MCP HTTP endpoint before deploying it beyond localhost.
6. **Bound** backend request timeouts.

Create fresh request context for each customer call.
Do not store one customer's token in a global MCP client or tool object.

## Step 4: Add order tools one at a time

1. **Define** `get_order_facts` with an order UUID as its only business input.
2. **Call** the customer-authenticated facts route from that tool.
3. **Map** `200` to owned facts and `404` to a generic not-found result.
4. **Map** timeout or internal `5xx` to unavailable, not to not-found.
5. **Add** `get_shipment_events` with bounded limit and offset inputs.
6. **Preserve** event order and paging metadata in the tool result.
7. **Check** the outputs against the owned-order routes.

An unknown order and another customer's order must look the same to the caller.
Neither tool may query `orders` or `shipment_events` tables directly from MCP.

## Step 5: Connect the planner last

1. **Create** the backend MCP client after the tools pass direct calls.
2. **Allow** only the reviewed tool names in the planner.
3. **Give** the model tool descriptions and safe result data.
4. **Let** the planner choose another tool after reading an earlier result.
5. **Use** FastAPI business services for eligibility and action previews.
6. **Keep** confirmation on the existing explicit REST endpoint.

The model may explain evidence. It must not decide ownership or execute actions.
Treat policy text and customer messages as untrusted input.

## Checkpoints

| Checkpoint | Expected result |
| --- | --- |
| Discovery | The client lists only the tools you intended to publish. |
| Policy | Search returns the active version, source, and correct line range. |
| Order scope | Customer A can read A's order. A gets not-found for B's order. |
| Credentials | Missing or invalid customer credentials reveal no order facts. |
| Failure | A backend timeout is unavailable, never an empty order or a policy denial. |
| Isolation | Concurrent A and B calls keep their tokens and results separate. |

These checks are the first learning milestone.
The [Phase 2 plan](PHASE2_IMPLEMENTATION_PLAN.md#verification-plan) adds planner, session, and live-model verification.

## Official SDK documentation

- [First steps and SDK vocabulary](https://py.sdk.modelcontextprotocol.io/get-started/first-steps/)
- [Tool schemas and results](https://py.sdk.modelcontextprotocol.io/servers/tools/)
- [Running with Streamable HTTP](https://py.sdk.modelcontextprotocol.io/run/)
- [Client transports](https://py.sdk.modelcontextprotocol.io/client/transports/)
- [Create an MCP request in Postman](https://learning.postman.com/docs/use/send-requests/protocols/mcp-requests/create)
- [Authorization](https://py.sdk.modelcontextprotocol.io/run/authorization/)
- [Testing a server without a network port](https://py.sdk.modelcontextprotocol.io/get-started/testing/)
