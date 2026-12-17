# ADR 0002: Ingest reviewed policies with a Kubernetes Job

- **Status:** Accepted; initial local ingestion and Job template implemented.
- **Date:** 2026-12-14
- **Scope:** Policy files, passage search, publication, and ingestion monitoring.

## Context

The development seed loads the same reviewed policy documents as ingestion.
It does not create passages or a search index.
Future MCP knowledge tools need passages with reliable citations.
Policy text and executable `rule_config` must describe the same rules.

Rich Markdown files can use different heading, list, table, and quote layouts.
An ingestion process must preserve those structures and their source locations.
It must not make a partly written policy visible to the backend.

## Decision

Keep reviewed Markdown and a versioned manifest in the repository.
Run ingestion as a Kubernetes Job after a policy change passes review.
Use a manual Job trigger for the portfolio deployment.
Allow a deployment pipeline to trigger the same Job later.
Consider a CronJob only when a separate document source needs regular checks.

The Job reads an immutable image containing the reviewed files.
It validates, parses, splits, hashes, and stores policy data.
It publishes complete versions in a database transaction.
The backend reads only published versions effective at request time.

```mermaid
flowchart LR
    Git[Reviewed Markdown and manifest] --> Image[Immutable application image]
    Image --> Job[Kubernetes ingestion Job]
    Job --> Parse[Validate and build passages]
    Parse --> Check{All checks pass?}
    Check -->|Yes| Commit[Commit version, documents, passages, and publication]
    Check -->|No| Rollback[Roll back policy changes]
    Commit --> DB[(Published policy data)]
    Rollback --> Old[(Previous effective version remains)]
    DB --> API[Backend decisions]
    DB --> Search[Knowledge search]
```

### Input and parsing

Keep policy type, version, effective range, `rule_config`, and document paths in the manifest.
Keep the policy prose in Markdown files.
Require a human reviewer to compare the prose with `rule_config`.
Do not expect a parser to prove that two rules agree.

Use `markdown-it-py` to identify Markdown blocks and source line ranges.
Use explicit rules to group blocks into passages.
Keep lists and tables together when splitting would change their meaning.
Flag unsupported syntax and oversized blocks for review.
Store the complete document beside its passages.

Each passage stores its document link, order, heading or location, text, and hash.
Search returns those fields with the policy type and version.
Start with PostgreSQL text search and a suitable GIN index.
Defer embeddings and pgvector search until the AI/MCP phase.

### Publication and failure behavior

Treat `effective_from` as inclusive and `effective_until` as exclusive.
Prevent overlapping published ranges for one policy type.
Add a database constraint or serialized publication check for this rule.
The current schema only checks that each individual range has valid endpoints.

Validate all files before changing published records.
Write each publication unit in one database transaction.
Close the previous range and publish the new version in that transaction.
Keep future versions inactive until their effective start time.
Reject changed content under an existing published version name.

On failure, roll back the policy transaction.
Keep the previous version available only while its effective range remains valid.
If no valid version exists, return an unavailable or indeterminate result.
Do not silently apply an expired policy.

The seed and ingestion command use one manifest in `fixtures/policies/`.
The seed creates versions and documents; ingestion adds passages.
New versions must close earlier ranges without overlap.

### Trigger and repeat behavior

Trigger the Job after the reviewed policy files reach the deployment image.
Run database migrations before the Job.
Pass database credentials through a Kubernetes Secret.
Keep the Job outside API startup and customer request handling.

A later merge pipeline can create a Job when policy files change.
A later CronJob can check an external source on a schedule.
Use `concurrencyPolicy: Forbid` if that CronJob is added.
Also use a database lock to protect publication from other triggers.

Kubernetes can retry failed Job Pods.
Make repeated input safe through version keys and content hashes.
Report unchanged input as a no-op.
Fail when an existing published version has different content.

### Monitoring and audit

Add an `ingestion_runs` table for durable run history.
Update run status outside the policy publication transaction.
Record the run ID, manifest hash, image version, status, and timestamps.
Record inserted and unchanged passage counts.
Record a safe error code when a run fails.
Record published version IDs and a safe error code.

Create a `running` row before publication.
Mark it `succeeded` after the publication transaction commits.
Mark it `failed` in a separate transaction after a rollback.
Reconcile stale `running` rows against Kubernetes Job status after a crash.

Write JSON logs to standard output with the run ID.
Check Kubernetes Job conditions and exit codes.
Alert when a Job fails or a run stays `running` too long.
Retain database run history after Kubernetes cleans up old Jobs.
Do not log database credentials or complete policy bodies.

### Search and access

Filter search to published, effective, non-deleted versions and documents.
Return bounded passages with source and location for citations.
Keep eligibility decisions on the backend's `rule_config` path.
Give the future MCP service read-only access to published policy data.
Do not give that role access to customer or order tables.

## Alternatives considered

| Option | Decision | Reason |
| --- | --- | --- |
| Ingest during API startup | Reject | Restarts could repeat writes and delay readiness. |
| Ingest through a public API | Reject | Customers must not publish policy data. |
| Use only a CronJob | Defer | Repository changes have a clear review and release event. |
| Use raw text splitting | Reject | It loses Markdown structure and source locations. |
| Use an LLM to derive rules | Reject | Policy publication needs reviewed, repeatable inputs. |

## Implementation checks

1. **Create** the passage and ingestion-run models with reviewed migrations.
2. **Build** a manifest validator and Markdown block parser.
3. **Build** a deterministic passage writer and search query.
4. **Add** publication checks and database concurrency protection.
5. **Package** the files and command in the application image.
6. **Run** the Job against a disposable database after migrations.
7. **Repeat** the Job and verify that identical input creates no duplicates.
8. **Fail** an invalid manifest and verify that old policy data remains active.
9. **Verify** that search returns only cited passages from active versions.

## References

- [Policy ingestion explanation](../KNOWLEDGE_INGESTION.md)
- [Kubernetes Jobs](https://kubernetes.io/docs/concepts/workloads/controllers/job/)
- [Kubernetes CronJobs](https://kubernetes.io/docs/concepts/workloads/controllers/cron-jobs/)
- [markdown-it-py parser](https://markdown-it-py.readthedocs.io/en/latest/using.html)
- [PostgreSQL text-search indexes](https://www.postgresql.org/docs/current/textsearch-indexes.html)
