#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

read -r app_host app_port log_level < <(
    uv run --locked python -c \
        'from app.core.config import settings; print(settings.app_host, settings.app_port, settings.log_level)'
)

exec uv run --locked uvicorn app.main:app \
    --reload \
    --host "$app_host" \
    --port "$app_port" \
    --log-level "$log_level"
