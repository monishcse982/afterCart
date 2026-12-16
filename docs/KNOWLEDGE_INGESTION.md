# Policy knowledge ingestion

## What this code does

The ingestion command reads reviewed Markdown policy files.
It stores the complete documents and searchable passages in PostgreSQL.
It publishes a policy version only after all its data passes validation.

Aftercart uses policy data in two ways:

| Data | Consumer | Purpose |
| --- | --- | --- |
| `rule_config` | Backend decision service | Apply deterministic eligibility rules to verified order facts. |
| Policy passages | `PolicyRepository.search_passages` | Find text and source lines that explain a rule. |

A reviewer must check that the Markdown and `rule_config` agree.
The parser checks data shape; it cannot prove that prose states the same rule.
Search does not make eligibility decisions.

## Where the code lives

| File | Responsibility |
| --- | --- |
| [`app/db/policy_ingestion.py`](../app/db/policy_ingestion.py) | Validate files, build passages, record runs, and publish versions. |
| [`app/db/models/policy_versions.py`](../app/db/models/policy_versions.py) | Store policy type, version, rule settings, effective dates, and publication state. |
| [`app/db/models/policy_documents.py`](../app/db/models/policy_documents.py) | Store complete Markdown, title, source, and document hash. |
| [`app/db/models/policy_passages.py`](../app/db/models/policy_passages.py) | Store searchable blocks with source locations. |
| [`app/db/models/ingestion_runs.py`](../app/db/models/ingestion_runs.py) | Record each ingestion attempt and its outcome. |
| [`app/db/repository/policy.py`](../app/db/repository/policy.py) | Read current versions and search active passages. |
| [`app/migrations/0001_initial.py`](../app/migrations/0001_initial.py) | Create tables, constraints, and the PostgreSQL search index. |
| [`deploy/k8s/policy-ingestion-job.yaml`](../deploy/k8s/policy-ingestion-job.yaml) | Run the same command as a one-off Kubernetes Job. |

The command has no public API route.
The backend does not ingest files during a customer request.

## Input: a manifest and Markdown files

The default input is [`fixtures/policies/manifest.json`](../fixtures/policies/manifest.json).
Each entry names one file and one policy type.
The file path is relative to the manifest directory.

```json
{
  "policy_type": "return",
  "version": "AFTER_CART_DECEMBER_16_1797379200",
  "effective_from": "2026-12-16T00:00:00Z",
  "title": "Returns and item review",
  "source": "aftercart/policies/returns",
  "file": "returns.md",
  "rule_config": {"window_days": 30}
}
```

The command accepts `return`, `damaged_item`, and `cancellation` policy types.
It allows at most one entry per policy type in each manifest.
It requires a timezone in `effective_from` and converts that time to UTC.
It checks `window_days` for return and damaged item policies.
It checks `allowed_statuses` for cancellation policies.
It rejects a file path that escapes the manifest directory.

The default manifest contains the three rich policy documents.
All three use one version name and become effective on 16 December 2026 UTC.
The epoch suffix records that effective instant in Unix seconds.

## Step 1: Build passages from Markdown

`load_manifest()` reads every policy file before publication starts.
It trims surrounding whitespace and adds one final newline.
It then calls `parse_passages()` for each document.

```mermaid
flowchart LR
    Manifest[Manifest entry] --> Validate[Check metadata and file path]
    Markdown[Markdown file] --> Normalize[Trim edges and add final newline]
    Validate --> Parse[MarkdownIt CommonMark parser with tables]
    Normalize --> Parse
    Parse --> Tree[SyntaxTreeNode top-level blocks]
    Tree -->|heading| Path[Update heading path]
    Tree -->|content block| Passage[Create PassageInput]
    Path --> Passage
    Passage --> Hash[Calculate SHA-256 hash]
```

`MarkdownIt("commonmark").enable("table")` creates tokens.
`SyntaxTreeNode` groups matching open and close tokens into a tree.
The code reads only the tree's top-level children.

A heading updates `heading_path`; it does not create a passage.
A paragraph, list, quote, table, or code block creates one passage.
The code keeps each list and table intact.
Bold text remains paragraph content unless the author writes a Markdown heading.

Each block has a `map` with a zero-based start and exclusive end line.
The code stores one-based, inclusive `start_line` and `end_line` values.
It copies the original Markdown lines for the block.
It prefixes those lines with the heading path for text search.
It assigns a zero-based `ordinal` within the document.

For example, the return example creates this table passage:

```text
ordinal:      3
block_type:   table
heading_path: ["Returns and item review", "Return window", "What the preview can decide"]
start_line:   16
end_line:     21
text:         Returns and item review / Return window / What the preview can decide
              | Recorded fact | Preview result | Reason |
              ...
```

The stored text contains the full table.
The example above shortens it only for display.
The parser rejects unsupported top-level blocks and content blocks over 12,000 characters.
It also rejects a document with no searchable content.
It does not silently split a large table or list.

`digest()` calculates SHA-256 hashes for documents and passage text.
`load_manifest()` also hashes the manifest and the document contents.
These hashes help detect changed input on a later run.

## Step 2: Record a run and publish data

The normal command calls `ingest()`.
It opens the database and creates an `ingestion_runs` row with status `running`.
It then validates the manifest and files.
A validation error marks the run `failed` before it changes policy data.

```mermaid
erDiagram
    POLICY_VERSION ||--o{ POLICY_DOCUMENT : contains
    POLICY_DOCUMENT ||--o{ POLICY_PASSAGE : contains
    INGESTION_RUN {
        uuid id
        string status
        string manifest_hash
        integer inserted_count
        integer unchanged_count
    }
    POLICY_VERSION {
        uuid id
        string policy_type
        string version
        json rule_config
        datetime effective_from
        datetime effective_until
        boolean is_published
    }
    POLICY_DOCUMENT {
        uuid id
        uuid policy_version_id
        string source
        string content_hash
    }
    POLICY_PASSAGE {
        uuid id
        uuid policy_document_id
        integer ordinal
        integer start_line
        integer end_line
        string content_hash
    }
```

`ingestion_runs` records an attempt; it does not own the policy rows.
Its `published_version_ids` JSON field lists the versions handled by a successful run.

```mermaid
flowchart TD
    Start[Start command] --> Run[Insert running ingestion run]
    Run --> Validate[Load and validate all files]
    Validate -->|error| Failed[Mark run failed]
    Validate -->|valid| Tx[Start database transaction]
    Tx --> Lock[Acquire PostgreSQL advisory transaction lock]
    Lock --> Publish[Check and write every policy type]
    Publish -->|error| Rollback[Roll back all policy changes]
    Rollback --> Failed
    Publish -->|success| Commit[Commit all policy changes]
    Commit --> Success[Mark run succeeded with counts and version IDs]
```

The advisory lock serializes this publisher across concurrent runs.
`_publish_one()` handles each policy inside the shared transaction.
One failed policy rolls back changes for all policy types in that manifest.

For an existing version, `_publish_one()` checks its rules, date, document, and passages.
It adds missing passages to a matching document.
It rejects changed data under an existing version name.
A second run with the same input adds no policy rows.

For a new version, `_publish_one()` checks the latest published range.
It closes an open prior range at the new `effective_from` time.
It creates the new version as unpublished.
It writes the complete document and all passages.
It marks the new version published before the transaction commits.

`effective_from` is inclusive.
`effective_until` is exclusive.
In a fresh database, only the December version exists.
It is active from 16 December 2026 UTC onward.
For a later version, the command closes the previous range at the new start.
The command rejects a new version that overlaps the latest published range.

A passage ID uses UUIDv5 from the document ID and its ordinal.
The database also requires a unique `(policy_document_id, ordinal)` pair.
The migration checks that ordinals and line numbers are valid.

The run row stores inserted and unchanged **passage** counts.
It also stores the published version IDs and an optional image version.
On failure, it stores the exception class as a safe `error_code`.
A process crash can leave a run marked `running`; an operator must reconcile it.

## Step 3: Search published passages

`PolicyRepository.search_passages()` uses PostgreSQL full-text search.
The migration creates a GIN index on `to_tsvector('english', text)`.
The query uses `websearch_to_tsquery('english', query)` and ranks matches.

```mermaid
flowchart LR
    Query[Search words] --> Search[PostgreSQL full-text search]
    Search --> Filter[Keep published, effective, undeleted versions]
    Filter --> Results[Passage text, title, source, version, and lines]
    Results --> Future[Future MCP knowledge tool]
```

The repository excludes deleted passages, documents, and versions.
It accepts an optional policy type and a result limit from 1 to 50.
It returns source and line fields for citations.
No customer-facing route or MCP tool calls this method yet.
The decision service still reads `rule_config` from the effective policy version.

## Run the command locally

**Check the database state first.**
The merged `0001_initial` migration creates the ingestion tables only on a fresh database.
If an older `0001_initial` was already applied, `migrate` will not replay it.
Preserve that database with a new forward migration, or rebuild a disposable database.
Do not delete migration history from a populated database to force a replay.

1. **Apply** the current initial migration to a fresh database.
2. **Seed** the synthetic policies using the [seed procedure](SEED_DATA.md).
3. **Run** a dry run from the repository root:

   ```sh
   uv run --locked python -m app.db.policy_ingestion --dry-run
   ```

4. **Review** the output and compare the Markdown with `rule_config`.
5. **Run** ingestion to add the policy passages:

   ```sh
   uv run --locked python -m app.db.policy_ingestion
   ```

6. **Run** the same command again to confirm the unchanged counts.
7. **Check** the saved run and passages in your database client:

   ```sql
   SELECT id, status, inserted_count, unchanged_count, error_code, finished_at
   FROM ingestion_runs ORDER BY started_at DESC LIMIT 5;

   SELECT d.source, p.ordinal, p.start_line, p.end_line, p.heading_path
   FROM policy_passages p
   JOIN policy_documents d ON d.id = p.policy_document_id
   ORDER BY d.source, p.ordinal;
   ```

The default dry run produces 10 return, 15 damaged item, and 9 cancellation passages.
`--dry-run` reads files and prints counts; it does not connect to the database.

If your database already contains `example-v2`, rerunning ingestion will not rename it.
Published versions are immutable to the normal ingestion command.
Use the [one-time development correction](../scripts/activate_december_policies.sql) after reviewing its checks.
Run the complete SQL file in your `after_cart` database client.
The script renames the three existing versions and keeps their 34 passages.
It marks the old `seed-v1` versions deleted while retaining their rows for history.
Then rerun the default ingestion command and expect 34 unchanged passages.

## Run the same code in Kubernetes

The [Job template](../deploy/k8s/policy-ingestion-job.yaml) runs the same Python module.
It uses the single policy manifest by default.
It requires an image with the app and fixture files under `/app`.
It reads `DATABASE_URL` from the `aftercart-database` Secret.
It also records `IMAGE_VERSION` in the run row.

1. **Apply** database migrations before the Job.
2. **Grant** the application role access to `policy_versions`, `policy_documents`, `policy_passages`, and `ingestion_runs`.
3. **Replace** the image and image-version placeholders in the Job template.
4. **Create** the required database Secret.
5. **Run** the Job and inspect its exit status and logs.
6. **Check** the `ingestion_runs` row for the final result.

If the migration role owns the new tables, grant the application role access:

```sql
GRANT SELECT, INSERT, UPDATE ON policy_passages, ingestion_runs TO aftercart_user;
```

The application role also needs write access to the existing policy tables.
The Job is a one-off task; the API does not start it.
A later deployment pipeline can trigger the same Job.
A later MCP service should use a separate read-only role.

## Current limits

- One manifest entry represents one document and one version for a policy type.
- Passage boundaries follow top-level Markdown blocks, not sentence or token counts.
- Bold labels do not become headings unless authors use heading syntax.
- The parser rejects unsupported top-level blocks and blocks over 12,000 characters.
- The command cannot prove that policy prose matches `rule_config`.
- The repository does not expose passage search through an API or MCP tool yet.
- The code does not create embeddings or use pgvector during ingestion.
- A crashed process can leave a `running` row for operator review.

## References

- [Implementation plan](IMPLEMENTATION_PLAN.md)
- [Ingestion architecture decision](adr/0002-policy-ingestion-and-publication.md)
- [Markdown token exploration script](../scripts/explore_markdown.py)
- [PostgreSQL text-search controls](https://www.postgresql.org/docs/current/textsearch-controls.html)
