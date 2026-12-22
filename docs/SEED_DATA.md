# Synthetic development seed

This seed loads a small, repeatable dataset for the Phase 1 REST APIs. It is an
operator command, not a public endpoint. Run it only against a disposable
development or demonstration database.

## Local procedure

1. Apply the current database migration.
2. Sign in with a real Cognito test account and call `GET /api/v1/me`. Copy the
   returned customer UUID. The seed does not create or impersonate a Cognito
   identity.
3. Run the command from the repository root:

   ```sh
   uv run --locked python -m app.db.seed --customer-id <customer-uuid>
   ```

   `../app.env` supplies `DATABASE_URL`. The command uses the application database
   role and needs normal insert/select permissions, not schema-change rights.
   The command uses the current UTC date unless `--as-of YYYY-MM-DD` is supplied.
   Record the date shown in its output and use that same date on reruns. Delivery
   dates are never silently changed. `SEED_CUSTOMER_ID` and `SEED_AS_OF` are
   equivalent environment variables for a Job.

4. Keep the command's JSON output. It lists the order and item UUIDs to put in
   the Postman collection variables. Call `GET /api/v1/orders` and the three
   `/policies/{policy_type}/current` routes to confirm the data is visible.
5. Create previews and confirmations through the APIs. The seed deliberately
   leaves `action_previews`, `action_requests`, and `audit_events` to those APIs.

An optional `--other-customer-id <uuid>` adds one order for a second real
Cognito-backed customer. Use that order ID with the first customer's token to
check the cross-customer `404` behavior.

## Scenarios

The command creates one order in each status: placed, processing, shipped,
delivered, and cancelled. It also creates one soft-deleted order. The delivered
order has an item delivered 5 days before the reference date (eligible for
return), one delivered 3 days before it (eligible for replacement), an item on
the inclusive 30-day return boundary, an item beyond it, an item with no
delivery date, and a soft-deleted item. Shipment events cover chronological
reads and pagination.

The three published policies are in `fixtures/policies/`. Their Markdown text
and `rule_config` agree: returns have a 30-day window, damaged-item replacements
have a 7-day window, and cancellation allows placed or processing orders.
The seed and ingestion command read the same manifest and Markdown files.
The seed creates each version and full document; ingestion adds passages.

UUIDs are deterministic for the seed version, customer, and scenario. Rerunning
the command inserts missing fixture rows and does not overwrite existing rows,
including orders changed by API actions. If a different policy of the same type is
already published with an overlapping effective period, or a seed policy has
changed in the database, the command fails and its transaction rolls back.
Rebuild the disposable database when changing published seed-policy content.
Run one seed Job at a time.

## Later Kubernetes Job

Run migrations first, then start a one-off Job using the same application
image and command:

```yaml
apiVersion: batch/v1
kind: Job
metadata:
  name: aftercart-seed
spec:
  backoffLimit: 2
  template:
    spec:
      restartPolicy: Never
      containers:
        - name: seed
          image: <aftercart-image-tag>
          command: ["python", "-m", "app.db.seed"]
          env:
            - name: DATABASE_URL
              valueFrom:
                secretKeyRef:
                  name: aftercart-database
                  key: url
            - name: SEED_CUSTOMER_ID
              value: "<customer-uuid>"
            - name: SEED_AS_OF
              value: "<YYYY-MM-DD>"
```

The image must contain the app and `fixtures/policies/`. Supply the customer
UUID through deployment configuration, never a hard-coded test identity in the
application image. The Job can be retried because IDs and insert behavior are
repeatable; it is not a replacement for migrations.
