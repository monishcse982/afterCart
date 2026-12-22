# Aftercart

The [implementation plan](docs/IMPLEMENTATION_PLAN.md) and
[Phase 1 API spec](docs/API_SPEC.md) describe the backend work and route contracts.
The [Phase 2 plan](docs/PHASE2_IMPLEMENTATION_PLAN.md) covers MCP and the AI workflow.
The [MCP build guide](docs/MCP_GETTING_STARTED.md) starts with read-only tools.

## Backend

Run `scripts/backend.sh` to start FastAPI. The script reads the host,
port, and log level from `app.env` through application settings.
The application exposes `GET /health/live`, `GET /health/ready`, and
customer-authenticated APIs under `/api/v1`.
Backend code lives in `app`.

Run `scripts/mcp.sh` in another terminal. The MCP server reads `mcp.env`
and checks backend readiness before serving tools. Start FastAPI first.

In IntelliJ IDEA, select the shared **Aftercart Backend** run configuration.
It runs `uvicorn` with the project `.venv` from the project root, where the
application settings load `app.env`.

## Database migrations

Set `DATABASE_URL` for the application and `MIGRATION_DATABASE_URL` for schema
changes in `app.env`. The migration user needs `CREATE` on the target schema to
create tables and the migration recorder. Tortoise uses `asyncpg` for both
connections. Apply migrations before starting the backend:

```sh
uv run --locked tortoise -c app.core.config.TORTOISE_ORM migrate
```

After changing models, generate and review a migration before applying it:

```sh
uv run --locked tortoise -c app.core.config.TORTOISE_ORM makemigrations
uv run --locked tortoise -c app.core.config.TORTOISE_ORM sqlmigrate models 0001_initial
```

Replace `0001_initial` with the migration name you want to inspect. Tortoise
uses the `MIGRATION_DATABASE_URL` for the migration CLI. The single
`0001_initial` migration includes passage search, run history, policy
publication state, confirmation
idempotency storage, and duplicate-cancellation protection. If an older copy
of `0001_initial` was already applied, editing its file does not update that
database. Rebuild a disposable development database from the current migration.
An existing database with the old `0001_initial` already recorded cannot gain
the new tables by rerunning `migrate`.

Customer routes use `COGNITO_ISSUER` and `COGNITO_CLIENT_ID`. The MCP order tools
use the same customer-authenticated order routes. The backend checks order
ownership on every call. See the [API spec](docs/API_SPEC.md) for the token
contract. To load synthetic
development orders and policy data after a real Cognito test account calls
`/api/v1/me`, follow the [seed procedure](docs/SEED_DATA.md).

## Policy ingestion

Apply database migrations first. The seed and ingestion commands use the same
policy manifest. Preview and ingest its 34 passages:

```sh
uv run --locked python -m app.db.policy_ingestion --dry-run
uv run --locked python -m app.db.policy_ingestion
```

The second run reports its ID. Inspect `ingestion_runs` for its counts and
status. Read [the ingestion guide](docs/KNOWLEDGE_INGESTION.md) before
publishing a new version. The Kubernetes Job template lives in
[deploy/k8s/policy-ingestion-job.yaml](deploy/k8s/policy-ingestion-job.yaml).
If an existing development database still has `example-v2`, use the
[one-time correction](scripts/activate_december_policies.sql) before rerunning ingestion.

## Code style

Run the backend unit tests with Python's standard library. They need no extra
test dependency or database connection:

```sh
uv run --locked python -m unittest discover -s tests -v
```

The [Phase 1 verification procedure](docs/PHASE1_VERIFICATION.md) still covers
PostgreSQL transactions, Cognito login, and deployment permissions.

Run `scripts/codestyle.sh` to check Python files with Ruff. Run
`scripts/codestyle.sh format` to apply Ruff's lint fixes and formatting.

Run `sh scripts/install-git-hooks.sh` once per clone to install the tracked
hooks into `.git/hooks`. An existing hook is backed up before replacement.
The pre-commit hook checks staged whitespace, blocked files, Ruff, and staged
secrets. The pre-push hook checks Ruff, the committed tree, and secrets in the
commits being pushed. Secret scanning requires an installed and authenticated
`ggshield` CLI. The script uses the Ruff version in `uv.lock` through
`uv run --locked`.

GitHub Actions runs Ruff, the unit tests, the content guard, and a Gitleaks
history scan on pull requests and pushes to `master`. A coverage gate is not
configured yet.

## Pull request checks

The workflow also validates GitHub Actions files. Set these checks as required
for `master` after the first workflow run creates their status names:

- `Python quality and unit tests`
- `GitHub Actions workflows`
- `Secret scan`

Require the branch to be up to date before merge. Zipp uses the same pattern.
Aftercart has no frontend, Helm chart, or container image yet, so those Zipp
checks do not apply here.
