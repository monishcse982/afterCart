# Technology Stack and Component Design

**Status:** Proposed

**Product:** AI Order Resolution System

**Related document:** [Product Requirements Document](PRD.md)

## 1. Purpose

This document records the proposed technology stack for the order resolution portfolio project. The project has two equally important goals:

1. Build a complete AI-enabled customer-support application.
2. Build a reusable test framework that evaluates business behavior, AI behavior, resilience, and performance.

The components below are recommendations, not an inventory of completed implementation. Exact package versions, model provider, authentication method, and performance targets remain implementation decisions. Pin dependencies and container images once the initial choices have been verified.

## 2. Stack at a glance

| Area | Proposed components | Responsibility |
| --- | --- | --- |
| Customer interface | React, TypeScript | REST requests for messages and actions; streamed HTTP events for chat output; order details, policy references, preview, and confirmation. |
| Application API | Python, FastAPI, Pydantic | HTTP endpoints, request validation, authentication integration, and application orchestration. |
| AI workflow | LangChain, LangGraph | Planner selects permitted MCP tools from the request and tool results; the workflow prepares the response. |
| MCP/knowledge service | Python, MCP SDK | Order tools call backend read APIs; knowledge tools search a read-only policy index and return cited passages. |
| Language model | One hosted model provider behind an adapter | Interpret requests and generate grounded explanations; support a deterministic stub for offline tests. |
| Policy retrieval | PostgreSQL, pgvector | Store versioned policy passages and embeddings for read-only search by MCP knowledge tools. |
| Application data | PostgreSQL, Tortoise ORM | Persist customers, orders, policy versions, action previews, requests, and audit events. |
| AI observability | Langfuse | Inspect AI traces, tool calls, model usage, and experiments. |
| System observability | OpenTelemetry, Prometheus, Grafana | Trace requests and inspect service latency, errors, throughput, and resource usage. |
| Functional testing | Pytest, HTTPX, Testcontainers | Unit, API, database, and integration testing. |
| Browser testing | Playwright with Pytest | Exercise a small set of critical customer journeys. |
| AI evaluation | DeepEval, Pytest | Evaluate responses, grounding, tool behavior, and conversation outcomes. |
| Performance testing | Locust | Run repeatable user journeys and workload profiles. |
| Local development | Docker, Docker Compose | Run the application and dependencies locally. |
| Orchestration | Kubernetes, Helm | Deploy and operate the system on a local cluster. |
| CI/CD | GitHub Actions, if hosted on GitHub | Run checks, build images, and publish reports. |

## 3. Component overview

```mermaid
flowchart LR
    Customer --> UI[React chat UI]
    UI -->|REST and streamed HTTP| API[FastAPI backend]
    API --> AI[Planner and response workflow]
    AI -->|MCP over Streamable HTTP| MCP[MCP and knowledge service]
    MCP -->|Order tools: customer-authenticated REST| API
    MCP -->|Knowledge tools: read-only search| KB[(Versioned policy index)]
    API -->|Tortoise ORM| DB[(Operational PostgreSQL)]
    AI -->|Model calls| LLM[Model provider]
```

FastAPI contains the planner, response workflow, business services, and customer-authenticated order APIs. The planner uses the customer request and prior tool results to select permitted MCP tools. It talks to the MCP service with the MCP protocol over Streamable HTTP. MCP order tools call customer order APIs over REST; MCP knowledge tools search the versioned policy index directly with read-only access. The index may use the same PostgreSQL deployment as operational data, with separate permissions. MCP never calls the chat endpoint, so this path does not start another workflow. The extra network round trip is intentional: exercising a real MCP client/server boundary is a core project goal, while the backend remains the source of truth for access and business rules. The UI and model provider do not connect to MCP or PostgreSQL directly. Local development runs the UI, FastAPI, MCP service, and PostgreSQL as separate components; observability and test tooling are additional services when enabled.

A typical journey is:

1. An authenticated customer asks about an order through the UI.
2. The UI sends the message to FastAPI over REST. FastAPI verifies the customer identity and starts the LangGraph workflow.
3. The planner interprets the request, asks for clarification if needed, and chooses permitted MCP tools. It may choose another tool after inspecting an earlier result.
4. MCP order tools call narrow backend read APIs with a verified, customer-bound context; the backend checks ownership. MCP knowledge tools search the policy index with read-only access and return versioned passages and citations.
5. MCP returns structured facts and source references. The workflow uses them to prepare an answer; a tool result is never treated as an authorization decision.
6. A deterministic business service checks authorization and eligibility.
7. FastAPI returns the explanation, supporting policy reference, and any structured action preview to the UI.
8. The customer confirms or rejects the preview through a backend REST endpoint. On confirmation, FastAPI revalidates the facts and executes an eligible action idempotently.
9. The result is persisted and shown to the customer; traces and metrics support diagnosis.

## 4. Application components

### 4.1 React and TypeScript

The interface presents the conversation, authorized order details, policy references, eligibility decision, action preview, confirmation control, and final result. It must show pending, failed, and uncertain states clearly.

The UI does not decide eligibility or authorization. All meaningful checks and state changes remain server-side. The first version should favor a straightforward customer journey over a large frontend framework or elaborate design system.

Send messages, preview confirmations, and status requests over HTTPS REST. For live chat output, stream server-sent events (SSE) in the message response; the browser can consume a streamed `POST` response with `fetch`. Use WebSockets later only if the product needs continuous two-way traffic such as voice or live collaboration. Keep the final message and action status durable so a dropped stream can be recovered with a normal REST request.

### 4.2 FastAPI and Pydantic

FastAPI exposes application endpoints for authentication, conversations, order data, previews, confirmations, and action status. Pydantic defines and validates request, response, tool, and structured model-output contracts.

The API derives customer identity from the authenticated session or token, never from a customer ID supplied in chat. Every order, session, preview, and action request is checked against that identity. The local demo may use pre-seeded users, but must still enforce server-side ownership.

FastAPI exposes an order facts route beside the customer order routes. It verifies the customer's Cognito access token and checks order ownership before returning facts. MCP has no access to operational order or action tables; its knowledge store credential is limited to reading published policy passages and metadata. The UI does not need to call the facts route, but that does not make it private.

The browser-facing REST and SSE contract is separate from the backend's MCP client connection. MCP tool calls use Streamable HTTP; MCP's calls to customer order APIs use REST. The frontend does not need an MCP client.

### 4.3 Deterministic business services

These services are the source of truth for order ownership, eligibility, action preview, confirmation, and state changes. They implement the fictional policies in the PRD, including inclusive calendar-day boundaries, missing data, policy version consistency, and allowed order states.

An eligibility decision returns `ELIGIBLE`, `INELIGIBLE`, or `INDETERMINATE` with structured reasons and supporting facts. State-changing actions require explicit confirmation bound to a specific preview and authenticated customer. At execution the backend rechecks authorization, policy version, eligibility, and current order state.

Use database transactions, appropriate constraints, and idempotency keys or equivalent controls so retries and concurrent confirmations cannot create duplicate action records. A model response or LangGraph interrupt alone does not enforce these guarantees.

### 4.4 LangChain and LangGraph

Use LangChain for model and embedding integrations and structured model outputs. The backend planner acts as an MCP client for order and knowledge tools. It interprets the customer request, chooses from an allowlist of tools, inspects tool results, and decides whether to call another tool or ask a question. This planning decision does not determine eligibility or authorize an action. The workflow synthesizes the customer-facing response from MCP results and deterministic backend decisions; the MCP service does not generate that response.

Use LangGraph to make the workflow and its state explicit, including a pause for customer confirmation. The backend still enforces authorization and confirmation when an action is executed. If workflow persistence is needed to resume after a restart, use a suitable persistent checkpointer and test recovery; graph state is not a substitute for the business database.

Start with one controlled workflow. Do not add multiple agents merely to demonstrate agent orchestration.

### 4.5 MCP/knowledge service

Run a separate MCP server for read-only tools such as authorized order lookup, shipment history, and versioned policy search. The backend planner discovers and invokes these tools through an MCP client during the first-party chat journey. Order tools call backend read APIs; knowledge tools query a versioned policy index using read-only credentials. Tool outputs have explicit schemas, source identifiers, policy versions, and clear missing-data or error states. The MCP server does not decide eligibility. The customer UI uses only REST with FastAPI.

Bind tool calls to a verified customer identity and authenticate service-to-service requests. Never trust a customer ID supplied by the model as proof of access. Put timeouts and bounded retries on MCP calls, preserve request and trace identifiers across services, and report unavailable evidence as unavailable rather than filling gaps with model output.

Keep action previews, confirmations, and writes in FastAPI business services. An MCP action tool can be considered later if an external MCP client needs it, but it must delegate to the same backend confirmation and idempotency rules.

### 4.6 Model provider and embeddings

Select one hosted model provider as the initial live-model baseline. Hide provider-specific calls behind a small interface so the application can use a deterministic stub in offline tests and compare providers later. Record model identity and configuration in evaluation and performance reports.

Choose an embedding model for the policy corpus and record its version with the index. Rebuild embeddings when the embedding model or policy version changes. Model selection, live-call budget, quotas, and any local-model experiment are open decisions.

### 4.7 Policy retrieval and pgvector

Store versioned policy documents and passage metadata, including source, policy version, and location for citations. Use PostgreSQL with pgvector to support semantic retrieval without adding a separate vector database. MCP knowledge tools read published passages and embeddings through a restricted, read-only connection. Compare retrieval quality against a simpler keyword-search baseline before assuming semantic search is better.

Keep order data and policy search distinct: order facts come from authorized structured queries; policy passages provide supporting context. Retrieved text is untrusted input. Eligibility comes from deterministic rules tied to the applicable policy version. A missing policy or a detected policy/rule mismatch leads to an indeterminate decision.

### 4.8 PostgreSQL and Tortoise ORM

PostgreSQL stores customers, orders, items, shipments, policy and rule versions, action previews, resolution requests, and audit events. Tortoise ORM provides asynchronous database access and its built-in migration CLI manages schema migrations.

The data model should support ownership checks, durable action results, duplicate-prevention constraints, and auditability. Apply migrations in local, test, and Kubernetes environments. Define backup and recovery expectations if the project later uses persistent environments beyond the local demo.

## 5. Observability

### 5.1 Langfuse: AI behavior

Use Langfuse to inspect model calls, retrieved policy passages, tool calls, model configuration, timings, and usage where available. Link an application request or test case to its AI trace through a shared identifier. Implement and verify this connection explicitly.

Use repository-versioned test datasets as the initial evaluation source of truth. DeepEval runs the automated AI assessments; Langfuse provides trace inspection and may later display linked scores or experiments. Do not assume integration between the two happens automatically.

Langfuse may initially run as a hosted service or separately from the application deployment. A self-hosted setup is a later learning option and has its own resource and operational requirements. Do not place secrets or unnecessary customer information in traces.

### 5.2 OpenTelemetry, Prometheus, and Grafana: system behavior

Use OpenTelemetry to instrument request and tool/service spans. Use Prometheus for application and infrastructure metrics, and Grafana to visualize them during functional and load tests.

Capture request and journey latency, throughput, error and timeout rates, database and tool latency, model-call latency, and resource usage. Where available, record tokens and estimated costs. Propagate a trace or correlation identifier across application and AI observations without exposing sensitive data.

Langfuse helps explain the AI execution; system monitoring helps explain the behavior of the complete application under load. Configure instrumentation to avoid duplicate spans and measure its overhead where it matters.

## 6. Test framework and components

The test framework is a first-class deliverable. It should be usable locally and in CI, with clear configuration, selectable suites, isolated test data, and actionable reports. Keep it independent of application internals where practical; use stable APIs and observable outcomes for end-to-end tests.

| Layer | Components | Main coverage |
| --- | --- | --- |
| Unit | Pytest | Business rules, date boundaries, state transitions, policy matching, and validation. |
| API and integration | Pytest, HTTPX, Testcontainers | API and MCP contracts, real PostgreSQL behavior, migrations, customer isolation, unavailable tools, and idempotency. |
| Browser end to end | Playwright, Pytest | Critical journeys through the customer interface, including confirmation and failure states. |
| AI evaluation | DeepEval, Pytest | Grounding, explanation quality, tool behavior, ambiguity, and conversation outcomes. |
| Performance | Locust | Full journeys, baseline, steady load, spike, soak, and slow or failing dependencies. |

Testcontainers provides isolated containerized dependencies such as PostgreSQL, allowing tests of transactions and constraints rather than mocking all database behavior. Use an image with the required pgvector extension for retrieval tests.

### 6.1 Dataset and scenario framework

Maintain versioned, readable scenarios containing customer messages, seeded order state, expected eligibility, expected actions, expected supporting policy, and tags. Data builders create synthetic customers and orders with fixed seeds and an injected clock. Keep expected labels outside data visible to the application.

Separate development cases from held-out evaluation cases by meaningful scenario variation. Add independently authored, human-reviewed cases to reduce generator bias. Generate large datasets on demand instead of committing bulk data.

### 6.2 AI evaluation design

Call the real application to collect outputs and evidence; do not evaluate only prewritten answers. Use exact assertions for customer ownership, eligibility result, action state, confirmation, and tool arguments where appropriate. Use DeepEval and a documented human-reviewed rubric for response quality and grounding. An LLM judge is not the sole authority for business outcomes.

Include paraphrases, multiple items, missing information, incorrect order references, conflicting data, misleading context, and prompt-injection attempts. For trajectory-level evaluations, collect the relevant execution trace using the supported DeepEval instrumentation for the chosen integration; verify any relationship to Langfuse trace identifiers separately.

Record application, model, prompt, policy, dataset, and evaluator versions. Track evaluation errors, incomplete runs, tokens, and cost where available. Establish quality thresholds after a baseline and review failures rather than relying on a default score.

### 6.3 Performance design

Use Locust to model status lookup, eligibility checks, and full preview/confirmation journeys. Include baseline, steady-load, spike, and soak profiles and selected dependency failures. Use two separately reported modes:

- **Stubbed model:** controlled response and latency for repeatable application regression tests.
- **Live model:** smaller, budget-limited runs including provider latency, rate limits, tokens, and cost.

Record environment, workload mix, data size and seed, concurrency or arrival rate, warm-up, duration, sample counts, and model configuration. Report p50/p95/p99 latency, throughput, errors, resource usage, and relevant tool/database/model latency. Check the load generator for saturation. Set numeric targets only after a measured baseline.

## 7. Deployment and CI

### 7.1 Local and Kubernetes environments

Use Docker Compose for the simplest reviewer and development setup, with separate UI, FastAPI, MCP, and PostgreSQL components. Provide a deterministic model mode so the main demo and fast test suite can run without paid API access.

Provide a local Kubernetes deployment packaged with Helm as a separate documented path. Include application configuration, secrets supplied outside source control, readiness and liveness checks, and an explicit plan for persistent data. Deploy required components incrementally and document resource requirements, including any separately hosted observability services.

Use Kubernetes to demonstrate an operational question, such as comparing a measured load profile before and after scaling application replicas. Record remaining bottlenecks and avoid claiming that scaling resolves provider or database constraints without evidence.

### 7.2 CI execution tiers

| Trigger | Proposed checks |
| --- | --- |
| Pull request | Lint, unit tests, API/integration tests, deterministic AI-workflow tests with a stub, and a small browser smoke suite. |
| Scheduled or manual | Budget-limited live-model AI evaluations using a versioned dataset. |
| Manual performance run | Reproducible Locust profile and captured application/monitoring results. |

Publish test and performance artifacts with version and environment details. A skipped, failed, or incomplete live evaluation must be visible as such. Store provider and observability credentials in the CI secret mechanism; do not commit them.

## 8. Implementation sequence

See the [implementation plan](IMPLEMENTATION_PLAN.md). It combines the backend foundation, Cognito integration, domain APIs, deterministic actions, and knowledge ingestion into Phase 1. The [Phase 2 plan](PHASE2_IMPLEMENTATION_PLAN.md) details MCP and the AI workflow.

## 9. Deferred options

- **Kafka or RabbitMQ:** consider if asynchronous order events or background processing become necessary.
- **Redis:** consider for a measured caching, shared ephemeral state, or rate-limiting need.
- **Multiple agents:** consider only if a concrete task benefits from them and evaluations demonstrate the benefit.
- **Dedicated vector database:** consider only when requirements or comparative tests justify another service.

## 10. Reference documentation

- [MCP Python SDK: host, client, server, and tools](https://py.sdk.modelcontextprotocol.io/get-started/first-steps/)
- [MCP Streamable HTTP transport](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)
- [FastAPI server-sent events](https://fastapi.tiangolo.com/tutorial/server-sent-events/)
- [LangGraph interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)
- [Langfuse LangChain and LangGraph integration](https://langfuse.com/integrations/frameworks/langchain)
- [DeepEval evaluation metrics](https://deepeval.com/docs/metrics-introduction)
- [pgvector](https://github.com/pgvector/pgvector)
- [Testcontainers for Python](https://testcontainers-python.readthedocs.io/en/latest/)
- [Playwright for Python](https://playwright.dev/python/docs/intro)
- [Locust](https://docs.locust.io/en/stable/what-is-locust.html)
