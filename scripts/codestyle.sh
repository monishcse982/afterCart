#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

case "${1:-check}" in
    check)
        uv run --locked ruff check .
        uv run --locked ruff format --check .
        ;;
    format)
        uv run --locked ruff check --fix .
        uv run --locked ruff format .
        ;;
    *)
        echo "Usage: $0 [check|format]" >&2
        exit 2
        ;;
esac
