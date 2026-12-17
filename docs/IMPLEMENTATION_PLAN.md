# Aftercart implementation plan

**Status:** Phase 1 complete per the local verification reported on 16 December 2026.

**Related documents:** [Product requirements](PRD.md), [stack and component design](STACK.md), [Phase 1 API specification](API_SPEC.md)

**Architecture decisions:** [API boundary for future MCP](adr/0001-api-boundary-for-future-mcp.md), [policy ingestion and publication](adr/0002-policy-ingestion-and-publication.md).

This plan groups the foundation and business-journey work into one backend phase. Only Phase 1 is detailed here. The later phases are named so the boundary is clear; their tasks and acceptance criteria will be written when we start them.

## Current implementation

- FastAPI registers health, customer, order, policy, preview, action, and internal read routes. The [development seed](SEED_DATA.md) loads synthetic orders and policy data.
- The merged `0001_initial` migration adds passage and run tables plus a search index. The [ingestion guide](KNOWLEDGE_INGESTION.md) describes the operator command and Job template.
- The user has run ingestion and verified 34 cited passages from the current December policy version.
- Confirmation uses a database transaction, row locks, and a conditional order update for cancellation.
- The API uses `/api/v1` routes, lowercase status values, and an injected clock. The initial demo uses UTC for calendar deadlines.
- Internal order routes use a service token and customer delegation.

## Phase 1 — Deterministic backend and knowledge ingestion

**Goal:** A customer with a valid Cognito identity can use REST APIs to read their orders, get a rule-based decision, preview an action, confirm it safely, and check the durable result. Versioned policy documents can be ingested and searched. No model, planner, MCP server, chat UI, or browser streaming is required in this phase.

### 1. Runtime and database foundation

1. Confirm the initial migrations are applied to a clean PostgreSQL database. Keep application and migration URLs separate; the runtime role should not need schema-change privileges.
2. Initialize and close Tortoise in FastAPI lifespan. Make `/ready` check database connectivity and keep `/live` independent of the database.
3. Add explicit `/api/v1` routing, Pydantic request/response models, consistent error bodies, request IDs, and structured logs. Do not return raw database exceptions or secrets.
4. Reconcile model enums and the [API specification](API_SPEC.md). Add migrations for the policy, idempotency, or audit fields identified below; review generated SQL and constraints before applying it.
5. Keep timestamps in UTC. Use UTC as the initial store time zone and calculate inclusive calendar deadlines with an injected clock.

**Done when:** the backend starts with the configured database, readiness fails when the database is unavailable, and a migration can be applied in a fresh environment without manual schema edits.

### 2. Cognito identity boundary

1. Use a Cognito **user pool** for customer sign-in. Configure a public web app client and managed login with authorization code plus PKCE for the future UI. An identity pool is unnecessary while the browser calls only Aftercart APIs.
2. Accept a Cognito **access token** on protected API requests. Verify its signature using the user pool JWKS and check expiry, issuer, `token_use=access`, and the expected app client (`client_id`). Cache signing keys and handle key rotation. Reject missing or invalid tokens with `401`.
3. Derive the application identity from the verified `(iss, sub)` pair. Look up or create the `customers` row on the first valid request in a race-safe way. Treat display name and email as profile data, never as the ownership key.
4. Seed synthetic orders only after their customer is linked to a real Cognito subject, or provide an explicit fixture mapping for test identities. Never accept a customer ID from a chat message, query parameter, or request body as proof of identity.
5. Keep user-facing authorization in one FastAPI dependency/service. Plan a separate, short-lived service credential and customer-bound delegation contract for the later MCP-to-backend internal APIs. Those APIs must recheck order ownership.

**Done when:** a valid token resolves the same customer on repeat requests; wrong issuer, client, token type, or signature is rejected; and one customer cannot fetch another customer's order, even by guessing its ID.

### 3. Customer and internal read APIs

Use the verified customer from the auth boundary for every customer route. Return `404` for an order or action outside that customer's scope, so IDs do not disclose another customer's data. Add pagination to collections and stable response schemas.

| Endpoint | Purpose |
| --- | --- |
| `GET /api/v1/me` | Return the mapped customer profile and identity-safe metadata. |
| `GET /api/v1/orders` | List the customer's orders with pagination. |
| `GET /api/v1/orders/{order_id}` | Return an owned order and its items. |
| `GET /api/v1/orders/{order_id}/shipment-events` | Return recorded shipment facts in time order. |
| `GET /api/v1/orders/{order_id}/action-requests` | List durable resolution requests for the owned order. |
| `GET /api/v1/policies/{policy_type}/current` | Return the currently published policy version and source information for display. |
| `GET /internal/v1/orders/{order_id}/facts` | Supply the later MCP order tool with a bounded, customer-scoped fact response. |
| `GET /internal/v1/orders/{order_id}/shipment-events` | Supply the later MCP shipment tool with customer-scoped events. |

The internal routes are separate from the chat route. They require service authentication and a verified customer-bound context; network location alone is not authorization. They call the same domain read services as public routes. The MCP server is not built in Phase 1.

**Done when:** the public and internal routes return matching facts for the same customer, all cross-customer reads fail, and malformed IDs and pagination inputs receive clear errors.

### 4. Versioned policy and knowledge ingestion

1. Store the fictional return, damage, and cancellation policies as reviewed Markdown fixtures in the repository. Each fixture has a policy type, version, effective range, source, and matching structured `rule_config`.
2. Add a publication state to `policy_versions` and a `policy_passages` model and migration, linked to `policy_documents`, with an ordinal, heading or location, passage text, and content hash. Keep the original whole document for audit and display. Only published versions are available to customer decisions and knowledge search.
3. Build a repeatable ingestion command that validates input, normalizes text, splits it into stable passages, computes hashes, and writes the version, document, and passages in one transaction. Re-running the same version and content must be safe; changing published content requires a new version.
4. Prevent overlapping published effective ranges for the same policy type and select the version effective at the decision time. Make the policy text and `rule_config` version agree before publication.
5. Add a PostgreSQL full-text or keyword search baseline filtered by policy type and version. Return passage text with source, version, and location so later MCP knowledge tools can cite it. Record inserted and unchanged passage counts and failed run status.
6. Prepare a restricted, read-only knowledge-store role for the later MCP service. It may read published policy metadata and passages, and must not read customer, order, or action tables. Choose the embedding model and add vector columns/indexes in the AI/MCP phase; passage ingestion itself has no model dependency.

Ingestion is an operator command in Phase 1, not a public customer API. Limit it to trusted operators and use the migration role only for schema changes.

**Done when:** ingestion is repeatable, a malformed or conflicting version leaves the database unchanged, the effective version is selected correctly, and search returns cited passages from only published versions.

### 5. Deterministic decisions and action APIs

Build one domain service for ownership, policy selection, eligibility, preview creation, confirmation, and status. The API and later AI workflow must call the same service.

| Endpoint | Purpose |
| --- | --- |
| `POST /api/v1/orders/{order_id}/previews` | Evaluate `return`, `replacement`, or `cancellation`; return a structured decision with reasons and supporting facts. Persist an expiring preview only when the decision is eligible. |
| `GET /api/v1/previews/{preview_id}` | Read a preview owned by the customer. |
| `POST /api/v1/previews/{preview_id}/confirm` | Confirm one preview using an idempotency key; return the durable action result. |
| `POST /api/v1/previews/{preview_id}/reject` | Reject an unused preview without changing the order. |
| `GET /api/v1/action-requests/{request_id}` | Read the durable result, including pending or uncertain status. |

1. Implement the PRD's inclusive calendar-day deadlines, item scope, duplicate-request rules, and allowed order states. Return `eligible`, `ineligible`, or `indeterminate` with machine-readable reason codes. Missing or conflicting facts produce `indeterminate` and no executable preview.
2. Bind each preview to the customer, order, item where relevant, policy version, order/item versions, and expiry. Require explicit confirmation of that preview; asking whether an action is possible is not confirmation.
3. On confirmation, use a database transaction and conditional version checks. Recheck ownership, current policy, expiry, and eligibility against fresh data. A stale preview returns a conflict and makes no state change. The model-level `save()` increment is insufficient for this step.
4. Persist an idempotency key and enforce uniqueness for repeated confirmations. Ensure cancellation also has duplicate prevention; the current partial unique index covers item actions only. Record action and audit events in the same transaction as the state change where practical.
5. Return success only after commit. If an external effect is later added and its outcome is uncertain, keep an `unknown` state that can be inspected; do not claim completion.

**Done when:** two concurrent confirmations create at most one action, retries return the same result, stale previews cannot act, and status lookup matches committed database state.

### 6. Seed data, verification, and handoff

1. Add small, deterministic seed fixtures covering each order state, delivery dates at policy boundaries, multi-item orders, shipment events, and prior requests. Keep all data synthetic.
2. Verify the API against PostgreSQL and real Cognito-issued test tokens. Cover valid identity, wrong customer, invalid token, missing policy, boundary dates, conflicting facts, duplicate confirmation, and concurrent confirmation. Keep this as focused backend verification; the larger browser, AI evaluation, and load suites come later.
3. Document local setup, migration, seed, ingestion, and API calls with placeholder credentials. Record the current OpenAPI schema and examples of eligible, ineligible, indeterminate, stale, and idempotent results.

### Phase 1 exit criteria

Use the [verification procedure](PHASE1_VERIFICATION.md) to record results against PostgreSQL and real Cognito tokens.
The project owner reports completing these checks against the local setup. The procedure remains available for repeat verification.

1. **Start** the API against a freshly migrated database. Confirm `/health/live` stays available and `/health/ready` reflects database availability.
2. **Resolve** a valid Cognito access token to the same customer on repeat requests. Reject missing, invalid, wrong-client, and ID tokens with `401`.
3. **Scope** order, preview, and action reads to that customer. Return `404` for another customer's IDs. Reject malformed IDs and pagination inputs with clear client errors.
4. **Compare** public and internal order facts for the same customer. Require the internal service token and signed delegation. Reject another customer's order through both routes.
5. **Evaluate** return, replacement, and cancellation previews. Check eligible, ineligible, and indeterminate outcomes. Check the inclusive day-30 and day-7 deadlines.
6. **Confirm** one eligible preview. Return `201` and one durable action. Replay its key with `200` and the same action ID. Reject key reuse for a different preview with `409`.
7. **Race** two confirmations of one preview with different keys. Return one `201` and one `409`. Commit exactly one action and one confirmation audit event.
8. **Reject** stale, expired, consumed, and rejected previews with `409`. Keep order and action state unchanged after each failed confirmation. A successful cancellation changes the order and increments its version once.
9. **Repeat** ingestion with the same manifest. Add no policy rows or passages. Fail invalid input without changing published policy data. Return only effective, published passages with version, source, and line citations.
10. **Limit** the later knowledge role to published policy data. Confirm it cannot read customer, order, preview, or action tables.

Phase 1 ends when these checks pass and a reviewer can reproduce them without an LLM, MCP server, or frontend.

## Later phases — headings only

- **Phase 2: AI planner and MCP/knowledge service.**
- **Phase 3: Customer chat UI and streamed responses.**
- **Phase 4: AI evaluation, broader test automation, observability, and deployment.**

## References

- [Amazon Cognito: PKCE authorization code flow](https://docs.aws.amazon.com/cognito/latest/developerguide/using-pkce-in-authorization-code.html)
- [Amazon Cognito: verify user pool JWTs](https://docs.aws.amazon.com/cognito/latest/developerguide/amazon-cognito-user-pools-using-tokens-verifying-a-jwt.html)
- [pgvector project](https://github.com/pgvector/pgvector)
