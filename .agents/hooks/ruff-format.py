#!/usr/bin/env python3
"""Antigravity PostToolUse hook: format and lint-fix edited Python files with Ruff."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

PATH_ARG_KEYS = ("Path", "TargetFile", "path", "file_path", "target_file")


def _extract_target_path(payload: dict, repo_root: Path) -> Path | None:
    tool_call = payload.get("toolCall")
    if not isinstance(tool_call, dict):
        return None
    args = tool_call.get("args")
    if not isinstance(args, dict):
        return None

    raw_path = None
    for key in PATH_ARG_KEYS:
        value = args.get(key)
        if isinstance(value, str) and value:
            raw_path = value
            break
    if raw_path is None:
        return None

    candidate = Path(raw_path)
    if not candidate.is_absolute():
        base = payload.get("cwd")
        base_dir = Path(base) if isinstance(base, str) and base else repo_root
        candidate = base_dir / candidate

    try:
        resolved = candidate.resolve()
        resolved.relative_to(repo_root)
    except (OSError, ValueError):
        return None

    if resolved.suffix != ".py" or not resolved.is_file():
        return None
    return resolved


def _find_ruff(repo_root: Path) -> str | None:
    venv_ruff = repo_root / ".venv" / "bin" / "ruff"
    if venv_ruff.is_file():
        return str(venv_ruff)
    return shutil.which("ruff")


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (ValueError, OSError):
        print("{}")
        return 0

    if not isinstance(payload, dict) or payload.get("error"):
        print("{}")
        return 0

    repo_root = Path(__file__).resolve().parents[2]
    target = _extract_target_path(payload, repo_root)
    if target is None:
        print("{}")
        return 0

    ruff = _find_ruff(repo_root)
    if ruff is None:
        print("{}")
        return 0

    subprocess.run(
        [ruff, "check", "--fix", "--quiet", str(target)],
        cwd=repo_root,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    subprocess.run(
        [ruff, "format", "--quiet", str(target)],
        cwd=repo_root,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )

    print("{}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
