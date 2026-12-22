# Product Requirements Document: AI Order Resolution System

**Status:** Draft

**Product:** AI Order Resolution System

**Audience:** Product, engineering, and quality engineering

**Scope:** First portfolio release

## 1. Product summary

The AI Order Resolution System is a simulated customer-support application for an online store. Customers use natural language to ask about an order, check return or damaged-item eligibility, or request cancellation. The system looks up authorized order data, checks versioned store policies and deterministic business rules, explains the result, and carries out eligible actions after explicit confirmation.

The project demonstrates a complete AI-enabled product: a customer-facing interface, backend services, a model-powered workflow, retrieval, durable data, observability, functional tests, AI evaluations, and performance tests. It uses synthetic customers and orders and a simulated store; it does not require access to a real merchant.

## 2. Problem and opportunity

Customers often need simple answers or actions that require information from several places: order status, shipment history, return policy, and prior requests. A general-purpose chatbot may invent facts, apply the wrong rule, or promise an action it did not complete.

The product must give useful, evidence-backed help while the backend remains responsible for access control, eligibility, and state changes. Its quality must be demonstrable through repeatable scenarios and honest test reports.

## 3. Goals

1. Let a customer complete the supported order-support journeys through a conversation and clear confirmation controls.
2. Make order access, policy decisions, and actions correct and traceable.
3. Explain decisions in plain language and identify the applicable policy source.
4. Make functional behavior, AI behavior, resilience, and performance independently testable.
5. Let a reviewer run the system locally with synthetic data and inspect sample results.
6. Demonstrate a separately deployed MCP service with discoverable, typed tools for authorized order facts and policy knowledge.

## 4. Users and key journeys

**Primary user:** A customer seeking help with their own order.

**Secondary user:** A reviewer or engineer evaluating the system, its decisions, and its test evidence.

| Journey | Customer request | Expected result |
| --- | --- | --- |
| Order status | “Where is my order?” | Show the current status and the latest available shipment event. |
| Return eligibility | “Can I return these shoes?” | Determine eligibility, explain it, and cite the applicable policy. |
| Damaged item | “My headphones arrived damaged. Can I get a replacement?” | Check damage-report eligibility and prepare a replacement request when eligible. |
| Cancellation | “Cancel my order.” | Check cancellation eligibility, present the proposed action, and perform it only after confirmation. |

When a request is ambiguous, the assistant asks a focused follow-up. When data is missing or contradictory, it explains the limitation and does not invent an answer or perform an action.

## 5. First-release scope

### In scope

- Customer-facing conversation and a way to select an authorized demo customer and order.
- Order lookup, shipment status, item-level return eligibility, damaged-item replacement requests, and order cancellation.
- Natural-language explanations linked to the applicable policy version and, where appropriate, order facts.
- An explicit preview and confirmation step for return, replacement, and cancellation actions.
- Durable storage for orders, action requests, conversation references, and audit events.
- A separate MCP/knowledge service that supplies authorized order facts and versioned policy evidence to the backend AI workflow.
- Synthetic data generation, deterministic functional tests, AI evaluations, and performance tests.
- Local container-based setup, operational visibility, and a reviewer-friendly demo.

### Out of scope for the first release

- Real payments, refunds, shipping labels, carrier bookings, inventory reservations, or actual replacement fulfillment.
- Real customer data, external merchant integrations, and production deployment as a requirement.
- Autonomous action without customer confirmation.
- Voice, image analysis, and multi-agent orchestration; these can be evaluated later if they solve a demonstrated need.

A return or replacement request records the simulated request; it does not imply that a refund or replacement shipment has occurred. A successful cancellation changes the simulated order state to cancelled.

## 6. Demo business policies

These are fictional product rules for the first release, not claims about any real store. The rules and their human-readable policy documents must share a version and be tested for consistency.

- **Return:** An item may be returned through the end of the 30th calendar day after its recorded delivery date. Only delivered items with no active or completed return for that item are eligible. A return request records the intention to return; it does not issue a refund.
- **Damaged item:** A replacement request for a damaged item may be created through the end of the seventh calendar day after delivery, provided there is no active or completed replacement request for that item. The system records a request; it does not guarantee stock or dispatch a replacement.
- **Cancellation:** An entire order can be cancelled only while its status is `PLACED` or `PROCESSING`. Orders already `SHIPPED`, `DELIVERED`, or `CANCELLED` cannot be cancelled through this flow.
- **Time calculation:** Use the store's configured time zone and calendar dates. The delivery date is day zero; the deadline is inclusive. Tests use an injected reference clock. The initial demo time zone is UTC.
- **Uncertainty:** Missing or conflicting order facts, an unavailable applicable policy, or an unknown state produces an indeterminate result. The assistant explains that the request needs review and does not create or execute the action.

For returns and replacement requests, a policy decision applies to a specific item. If an order contains multiple items and the intended item is unclear, the assistant asks which item the customer means.

## 7. Functional requirements

### 7.1 Identity and order access

- The application must associate each request with an authenticated customer identity; the server derives authorization from that identity rather than trusting an arbitrary customer ID supplied in chat.
- The demo may use pre-seeded accounts and a local authentication mechanism, provided the server enforces identity and ownership on every order, session, and action request.
- A customer must not read or act on another customer's order, even when the order ID is known. Responses must not reveal whether an unauthorized order exists.
- If the customer has multiple relevant orders, the assistant must ask the customer to select one without exposing another customer's data.

### 7.2 Order and shipment information

- The system must retrieve the current authorized order and relevant items.
- The status response must distinguish confirmed facts from missing information. If available, show the latest shipment event and timestamp; do not invent an estimated delivery date.
- The assistant must handle unknown order references, unavailable order data, and unsupported requests with a clear next step.

### 7.3 Policy retrieval and eligibility

- The system must ingest and version the demo policy documents. Policy references in answers must identify the source and version used.
- Eligibility must be determined by deterministic backend rules against the current order and the applicable policy version. The model must not make the final eligibility or authorization decision.
- The rule result must distinguish `ELIGIBLE`, `INELIGIBLE`, and `INDETERMINATE`, and include machine-readable reasons and supporting facts.
- If retrieved policy text conflicts with the versioned rules, the system must treat the decision as indeterminate and surface the mismatch.

### 7.4 Action preview, confirmation, and execution

- For eligible requests, present a structured preview that identifies the customer, order, item where applicable, action, and expected effect.
- Require explicit customer confirmation of that preview. A user asking whether an action is possible is not confirmation.
- Bind confirmation to the specific preview and authenticated customer. A later request to change the item or action requires a new preview and confirmation.
- At execution, recheck authorization, policy version, order state, and eligibility. If relevant facts changed, do not execute the stale preview; explain the change and present a new decision if appropriate.
- Handle duplicate confirmations and retries idempotently. Concurrent requests for the same operation must not create duplicate resolution records.
- Report success only after the action has been durably recorded. Show the request or cancellation reference and final status. If execution fails or its result is unknown, say so and provide a safe way to check status.

### 7.5 Conversation and user experience

- The chat UI must send messages and confirmations to the backend over HTTPS REST. The backend may stream answer and progress events over the HTTP response using server-sent events (SSE). The backend AI planner selects MCP tools for authorized order facts and policy evidence, then returns a structured result and explanation to the UI.
- The planner may select further tools after reading earlier results, but deterministic backend rules make eligibility and action decisions.
- The MCP service must return facts and source references; it must not generate the customer-facing answer or decide eligibility.
- The interface must show the relevant order, decision, policy reference, proposed action, confirmation control, and final result.
- The customer must be able to reject or abandon a preview without a state change.
- Responses must not promise stock, refunds, shipment, or completion that the simulated backend has not confirmed.

### 7.6 Observability and audit

- Record request and investigation identifiers, action lifecycle events, policy version, relevant tool outcomes, timing, errors, and model usage where available.
- Record who confirmed which action, when it was confirmed, and whether it succeeded, failed, or remained uncertain.
- Avoid recording secrets or unnecessary customer data in logs and traces. Provide a clear way to follow a journey through the system.

## 8. System design principles

The proposed first implementation uses a web UI, a FastAPI application, a separate MCP/knowledge service, PostgreSQL, and a model provider. Demonstrating MCP integration is a core project goal, so the first-party chat workflow uses MCP for order facts and policy knowledge. The UI calls FastAPI over REST and receives streamed chat events over HTTP when needed. FastAPI owns the planner and response workflow. The planner chooses MCP tools from the customer input and earlier tool results. MCP order tools call narrow backend read APIs for authorized order facts; MCP knowledge tools search published policy passages through read-only access to the knowledge index. The workflow uses those results to prepare the customer-facing answer. The backend applies deterministic eligibility and action rules. Docker Compose should provide a reproducible local environment.

The AI interprets requests, asks for missing details, selects permitted tools, and explains results. It treats customer messages and retrieved documents as untrusted data. Authorization, eligibility, confirmation, state transitions, and idempotency remain in the backend.

The backend authenticates the customer and binds each MCP call to that verified identity. The internal read APIs verify the service caller and customer context before returning data. The browser never calls MCP directly. Confirmations and state-changing actions use backend REST endpoints and deterministic business services, with a fresh authorization and eligibility check.

Store policy text and deterministic rules with explicit, matching version identifiers. A policy update must not silently change the meaning of an already confirmed action: execution rechecks the current applicable version and requests a new confirmation when necessary.

## 9. Synthetic data and evaluation dataset

### 9.1 Data to generate

Generate fictional customers, orders, items, order states, delivery dates, shipment events, and existing resolution requests. Generate or author fictional policy documents and their matching structured rule versions. No real customer information is required.

Use scenario templates for eligible and ineligible returns, damaged items, allowed and disallowed cancellations, ambiguous multi-item orders, duplicate requests, unauthorized access, missing data, and changed state between preview and confirmation.

### 9.2 Reproducibility and scale

- Provide fixed seeds, a generator version, and an injected reference clock so failures can be reproduced.
- Keep a small, readable sample for reviewers and generate larger datasets on demand; do not require committing bulk generated records.
- Maintain separate development and held-out evaluation cases. Hold out meaningful variations, not just random rows from near-identical examples.
- Keep expected outcomes and other private test labels outside the documents and tool responses available to the assistant.
- Include independently hand-authored and reviewed cases so the generator's assumptions do not define the entire benchmark.

## 10. Quality and test requirements

### 10.1 Deterministic functional tests

- Unit-test eligibility, date boundaries, policy version matching, confirmation handling, and state transitions.
- Integration-test the API, database, policy retrieval, authorization, and action persistence using isolated data.
- Test the MCP tool contracts, customer isolation, policy references, timeouts, and unavailable-service behavior through the backend workflow.
- Exercise customer journeys end to end, including refusal, abandonment, state changes after preview, retries, and unavailable dependencies.
- Test concurrent duplicate confirmation and verify exactly one durable action record and the correct final order state where applicable.
- Test access to another customer's order, session, preview, and action reference.

### 10.2 AI evaluation

Use a versioned, human-reviewed dataset with customer messages, expected tool and decision behavior, evidence requirements, and expected action outcomes. Cover paraphrases, ambiguity, multiple items, ineligible requests, missing evidence, conflicting information, and prompt-injection attempts in messages or retrieved text.

Use exact checks for authorization, structured fields, tool contracts, confirmation, and state changes. Use a documented rubric and human review for explanations and policy grounding. An LLM judge may assist, but must not be the sole authority on business outcomes. Record model, prompt, policy, dataset, and evaluator versions and track cost where possible.

Fast deterministic tests must run without a paid model call. Live-model evaluations should be separately selectable, budget-limited, and report failures and incomplete runs explicitly.

### 10.3 Performance and resilience

Define a repeatable workload for order status, policy/eligibility checks, and full resolution journeys. Include baseline, steady load, spike, and soak profiles, plus dependency slowdown and failure cases.

Run a deterministic stubbed-model profile to measure application behavior and a smaller, budget-limited live-model profile to measure the full experience. Record environment, seed/data size, workload mix, concurrency or arrival rate, warm-up, duration, sample counts, and model configuration.

Measure throughput, p50/p95/p99 journey latency, error and timeout rates, database and tool latency, resource usage, and model tokens and cost where available. Check the load generator for saturation. Establish initial numerical targets after a baseline run, document them, and report actual results and limitations; do not present unmeasured capacity claims.

## 11. Release acceptance criteria

The first release is ready for portfolio demonstration when:

1. A reviewer can start the system locally, load the sample data, and run the four supported journeys using documented steps.
2. Authorized customers can access only their own orders and actions; cross-customer access attempts are covered by passing tests.
3. Eligibility decisions follow the documented policy, including date boundaries, missing data, and the applicable policy version.
4. Actions require explicit confirmation, are revalidated at execution, are durably recorded, and do not duplicate under retries or concurrent confirmations.
5. The assistant explains decisions using the relevant policy source and does not claim an uncompleted action succeeded.
6. Deterministic unit, integration, and end-to-end tests pass, and their execution instructions are documented.
7. A versioned AI evaluation report shows results, failure cases, model configuration, and known limitations; thresholds are chosen and justified after baseline evaluation.
8. At least one reproducible performance report includes the workload, environment, observed results, and an analysis of a bottleneck or limitation.
9. The repository includes a concise architecture explanation, a test strategy, and a short demo path.
10. The chat workflow retrieves authorized facts and policy evidence through the MCP service, and its failure path is covered by tests.

## 12. Delivery sequence

See the [implementation plan](IMPLEMENTATION_PLAN.md) for the phase order. Phase 1 covers the deterministic backend and knowledge ingestion. The [Phase 2 plan](PHASE2_IMPLEMENTATION_PLAN.md) covers MCP and the AI workflow.
