# Phase 1 backend verification

## Automated unit checks

Run the local unit suite before the manual checks:

```sh
uv run --locked python -m unittest discover -s tests -v
```

The unit suite checks JWT rejection, delegation scope, ownership at the service
boundary, preview input, policy parsing, and decision deadlines. It uses mock
keys and an injected clock. It does not contact Cognito or write to a database.
Use the steps below to verify token issuance, PostgreSQL constraints, concurrent
confirmation, idempotency, ingestion publication, and read-only database grants.

Use this procedure with a disposable PostgreSQL database and real Cognito test accounts.
The [Postman collection](../postman/Aftercart.postman_collection.json) contains the public requests.
Record the responses and database rows for each check.

## 1. Prepare known data

1. **Apply** the current migration to the disposable database.
2. **Start** FastAPI with the same `.env` used by the seed and ingestion commands.
3. **Call** `GET /health/live` and `GET /health/ready`; expect `200` from both.
4. **Sign in** as customer A through Cognito and call `GET /api/v1/me`.
5. **Save** customer A's UUID and access token in your local Postman environment.
6. **Sign in** as customer B and save its UUID and access token separately.
7. **Run** the seed with customer A and optional customer B:

   ```sh
   uv run --locked python -m app.db.seed \
     --customer-id 84c467ae-0ac6-4ecc-9c63-94dc8d7a7a54 \
     --other-customer-id 04ec8b65-72c1-4391-8e87-056bbd2dab3f \
     --as-of <today-in-UTC>
   ```

8. **Save** the seed output. It contains the order and item UUIDs used below.
9. **Run** the policy ingestion command and record its run ID.

Use the same UTC date as `--as-of` for the boundary checks.
If the date changes before testing, rebuild the disposable fixtures with a new date.
The seed will not silently change existing delivery dates.

## 2. Check identity and ownership

1. **Call** `GET /api/v1/me` twice with customer A's access token.
   Expect the same customer UUID in both responses.
2. **Call** `GET /api/v1/orders/{order_id}` with an order owned by customer A.
   Expect `200` and the seeded order details.
3. **Call** the same route with customer B's seeded order and customer A's token.
   Expect `404`, matching the response for an unknown order UUID.
4. **Call** `GET /api/v1/me` without a token and with an invalid token.
   Expect `401` for each request.
5. **Call** the route with a Cognito ID token instead of an access token.
   Expect `401` because the backend requires `token_use=access`.
6. **Check** a wrong-client access token when a second app client is available.
   Expect `401`.
7. **Send** a malformed order UUID and invalid pagination values.
   Expect a client error, with no server exception or data disclosure.

## 3. Check decisions before changing an order

Use `POST /api/v1/orders/{order_id}/previews` from the Postman collection.
Record each `decision`, `reason_codes`, and `preview` value.

| Seed fixture | Request body | Expected result |
| --- | --- | --- |
| Delivered order, `return_eligible` item | `{"action_type":"return","item_id":"<item-id>"}` | `eligible`; a pending preview. |
| Delivered order, `return_boundary` item | Same action and its item ID | `eligible` on the inclusive day-30 boundary. |
| Delivered order, `return_expired` item | Same action and its item ID | `ineligible`; `preview: null`. |
| Delivered order, `missing_delivery_date` item | Same action and its item ID | `indeterminate`; `preview: null`. |
| Delivered order, `replacement_eligible` item | `{"action_type":"replacement","item_id":"<item-id>"}` | `eligible` within seven days. |
| Placed order | `{"action_type":"cancellation"}` | `eligible`; a pending preview. |
| Shipped order | `{"action_type":"cancellation"}` | `ineligible`; `preview: null`. |

Use a new preview for each confirmation scenario.
Keep the placed order unused until the concurrency check.

## 4. Check idempotency and durable status

Use the eligible `return_eligible` preview.

1. **Confirm** it with a new `Idempotency-Key` header and no body.
   Expect `201`, a `succeeded` action request, and a new action ID.
2. **Repeat** the request with the same key and preview UUID.
   Expect `200` and the same action ID.
3. **Read** `GET /api/v1/action-requests/{request_id}`.
   Expect the same durable result.
4. **Read** `GET /api/v1/orders/{order_id}/action-requests`.
   Expect the action once in the owned order's list.
5. **Confirm** a different preview with the first key.
   Expect `409`; a key belongs to only one preview.
6. **Check** the first preview with `GET /api/v1/previews/{preview_id}`.
   Expect status `consumed`.

For a separate pending preview, call `POST /api/v1/previews/{preview_id}/reject`.
Expect status `rejected`.
Confirm that preview and expect `409` with no new action.

## 5. Race two confirmations

Create one cancellation preview for the placed order.
Record its preview UUID and the order's current `version`.
Use two **different** idempotency keys for the same preview.

```mermaid
sequenceDiagram
    participant A as Confirm A
    participant B as Confirm B
    participant DB as PostgreSQL
    A->>DB: Lock and confirm preview
    B->>DB: Wait for lock
    DB-->>A: 201 and one committed action
    DB-->>B: 409 because preview is consumed
```

To send both requests at nearly the same time, run this from the repository root.
The prompt hides the access token from shell history.

```sh
uv run --locked python - <<'PY'
from concurrent.futures import ThreadPoolExecutor
from getpass import getpass
from json import loads
from threading import Barrier
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

base_url = input("Base URL [http://localhost:8000]: ").strip() or "http://localhost:8000"
preview_id = input("Cancellation preview UUID: ").strip()
token = getpass("Cognito access token: ")
barrier = Barrier(2)


def confirm(key):
    request = Request(
        f"{base_url}/api/v1/previews/{preview_id}/confirm",
        data=b"",
        method="POST",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": key},
    )
    barrier.wait()
    try:
        with urlopen(request, timeout=15) as response:
            return response.status, loads(response.read())
    except HTTPError as error:
        return error.code, loads(error.read())


with ThreadPoolExecutor(max_workers=2) as pool:
    results = list(pool.map(confirm, (f"race-a-{uuid4()}", f"race-b-{uuid4()}")))

for status, body in results:
    print(status, body.get("id"), body.get("detail"))
PY
```

Expect one `201` and one `409`.
The winner can be either request.
Retry the winning key and expect `200` with its original action ID.
Then check the database rows in section 7.

## 6. Check stale previews and customer scope

1. **Create** two cancellation previews for the untouched processing order.
2. **Confirm** the first preview with a new key; expect `201`.
3. **Confirm** the second preview with another key; expect `409`.
4. **Check** that the processing order has one cancellation action.
5. **Wait** until a separate pending preview passes its `expires_at` time.
6. **Confirm** the expired preview; expect `409` and no action.
7. **Create** a preview as customer B for B's owned order.
8. **Confirm** B's preview with B's token and a new key.
9. **Read** B's preview and action IDs with customer A's token.
   Expect `404` for both resources.

## 7. Check committed rows

Replace the UUID placeholders in these read-only queries.
Run them in your PostgreSQL client after the concurrency check.

```sql
SELECT id, status, version
FROM orders
WHERE id = '<placed-order-uuid>'::uuid;

SELECT id, status, order_version
FROM action_previews
WHERE id = '<race-preview-uuid>'::uuid;

SELECT id, preview_id, status, action_type
FROM action_requests
WHERE preview_id = '<race-preview-uuid>'::uuid;

SELECT id, event_type, action_request_id
FROM audit_events
WHERE preview_id = '<race-preview-uuid>'::uuid;
```

Expect one `succeeded` cancellation action and one `action_confirmed` audit event.
Expect the preview to be `consumed`.
Expect the order to be `cancelled` and its version to increase by one.
Failed and replayed requests must not add another action or audit event.

## 8. Check internal reads and policy knowledge

1. **Configure** the separate Cognito service client, internal scope, and delegation secret.
2. **Get** a service access token for that client.
3. **Issue** a short-lived customer delegation for customer A after verifying A's identity.
4. **Call** `/internal/v1/orders/{order_id}/facts` with both credentials.
   Compare its order facts with the public owned order response.
5. **Call** the internal route for B's order with A's delegation.
   Expect `404`.
6. **Remove** either credential and repeat the internal call.
   Expect an authentication failure.
7. **Repeat** policy ingestion with the same manifest.
   Expect zero inserted passages and 34 unchanged passages.
8. **Search** for `return window` with `PolicyRepository.search_passages`.
   Expect the active December version, source, text, and line numbers.
9. **Run** an invalid manifest against the disposable database.
   Expect a failed `ingestion_runs` row and unchanged published policy data.
10. **Test** the read-only knowledge role after creating it.
    It must read policy data and fail to read customer, order, preview, or action tables.

The internal order routes have no production caller yet.
The future MCP service will supply that caller.
Do not mark internal parity complete until both credentials and ownership checks pass.

## Record the result

For each scenario, record the request, response status, relevant UUIDs, and database checks.
Mark a scenario **pending** when its required Cognito client, second user, or database role is unavailable.
The [Phase 1 exit criteria](IMPLEMENTATION_PLAN.md#phase-1-exit-criteria) pass only after every required scenario has evidence.
