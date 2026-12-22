# Aftercart Project Guidelines

Follow the Python toolchain, formatting, and linting rules defined in
`pyproject.toml` (the single source of truth).

## Python Version and Dependencies

- Target Python `>=3.12` (`[project].requires-python = ">=3.12"`,
  `[tool.ruff].target-version = "py312"`). Local runtime in `.python-version` is
  `3.15`.
- Use modern Python 3.12+ syntax and built-in generic types (enforced by Ruff's
  `UP` rules).
- Dependencies are managed with `uv` (`pyproject.toml` and `uv.lock`). Do not
  edit dependencies without keeping `uv.lock` in sync.

## Formatting and Linting (Ruff)

All Python code must conform to `[tool.ruff]` in `pyproject.toml` using the
pinned dev dependency `ruff==0.17.7`:

- **Line length**: 88 characters max (`line-length = 88`).
  - Exception: `app/migrations/*.py` ignores `E501` so Tortoise ORM field
    definitions and SQL remain readable.
- **Quotes**: Double quotes (`quote-style = "double"`).
- **Indentation**: 4 spaces (`indent-style = "space"`).
- **Lint rules** (`select = ["E", "F", "I", "UP", "B"]`):
  - `E`: pycodestyle errors (including `E501` line length).
  - `F`: Pyflakes (unused imports/variables, undefined names).
  - `I`: isort (import sorting and grouping).
  - `UP`: pyupgrade (Python 3.12+ idioms).
  - `B`: flake8-bugbear (common bugs and design issues).

## Required Verification Commands

After modifying Python files, verify formatting, linting, and unit tests pass
before finishing:

- **Lint and format check** (matches CI and `.githooks/pre-commit`):
  - In standard environments: `scripts/codestyle.sh check` (or
    `scripts/codestyle.sh format` to apply fixes).
  - Inside restricted sandboxes where `uv` cannot access macOS system proxy
    settings: run the pinned binaries directly:
    - `.venv/bin/ruff check .`
    - `.venv/bin/ruff format --check .`
    - Auto-fix: `.venv/bin/ruff check --fix . && .venv/bin/ruff format .`
- **Unit tests** (stdlib `unittest`, no DB required):
  - `uv run --locked python -m unittest discover -s tests -v`
  - Or directly: `.venv/bin/python -m unittest discover -s tests -v`

## Repository Hygiene

- Never commit secrets, `app.env` / `*.env` files, or local artifacts
  (`.venv`, `.ruff_cache`, `.idea`, `*.db`, keys/certs). These are enforced by
  `scripts/check-git-content.py`, `.githooks/`, and GitHub Actions.
