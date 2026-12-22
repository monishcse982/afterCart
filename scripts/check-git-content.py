#!/usr/bin/env python3
"""Reject local artifacts and obvious credentials before they enter Git."""

import argparse
import os
import re
import subprocess
import sys
from pathlib import PurePosixPath

BLOCKED_PARTS = {
    ".idea",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    "__pycache__",
    "htmlcov",
}
BLOCKED_NAMES = {
    ".coverage",
    ".DS_Store",
    "coverage.xml",
    "credentials.json",
    "id_ed25519",
    "id_rsa",
}
BLOCKED_SUFFIXES = {".db", ".key", ".log", ".p12", ".pem", ".pfx", ".pyc", ".sqlite"}
SECRET_PATTERNS = {
    "private key": re.compile(rb"-----BEGIN [A-Z ]+ PRIVATE KEY-----"),
    "AWS access key": re.compile(rb"AKIA[0-9A-Z]{16}"),
    "GitHub token": re.compile(rb"gh[psu]_[A-Za-z0-9_]{20,}"),
}


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", *args], stderr=subprocess.PIPE)


def paths_for(mode: str, revision: str | None) -> list[str]:
    if mode == "staged":
        output = git("diff", "--cached", "--name-only", "-z", "--diff-filter=ACMR")
    elif mode == "revision":
        assert revision is not None
        output = git("ls-tree", "-r", "--name-only", "-z", revision)
    else:
        output = git("ls-files", "-z")
    return [
        part.decode("utf-8", "surrogateescape") for part in output.split(b"\0") if part
    ]


def content_for(path: str, mode: str, revision: str | None) -> bytes:
    if mode == "staged":
        return git("show", f":{path}")
    if mode == "revision":
        assert revision is not None
        return git("show", f"{revision}:{path}")
    if os.path.islink(path):
        raise ValueError(f"symlink in tracked files: {path}")
    with open(path, "rb") as file:
        return file.read()


def path_problem(path: str) -> str | None:
    parts = PurePosixPath(path).parts
    name = parts[-1]
    if any(part in BLOCKED_PARTS for part in parts):
        return "local artifact directory"
    if name in BLOCKED_NAMES or name.startswith(".coverage."):
        return "local artifact or credential file"
    if (
        name == ".env"
        or name.startswith(".env.")
        or name.endswith(".env")
        or ".env." in name
    ) and not name.endswith((".env.example", ".env.sample", ".env.template")):
        return "environment file"
    if PurePosixPath(name).suffix.lower() in BLOCKED_SUFFIXES:
        return "local artifact or credential file"
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--staged", action="store_true", help="scan the Git index")
    source.add_argument(
        "--tracked", action="store_true", help="scan tracked working files"
    )
    source.add_argument("--revision", metavar="REV", help="scan one committed tree")
    source.add_argument("--paths", nargs="+", metavar="PATH", help="scan named files")
    args = parser.parse_args()
    mode = "staged" if args.staged else "revision" if args.revision else "tracked"

    failures = []
    try:
        paths = args.paths if args.paths else paths_for(mode, args.revision)
        for path in paths:
            problem = path_problem(path)
            if problem:
                failures.append(f"{path}: {problem}")
                continue
            data = content_for(path, mode, args.revision)
            if b"\0" in data:
                continue
            for label, pattern in SECRET_PATTERNS.items():
                if pattern.search(data):
                    failures.append(f"{path}: possible {label}")
    except (OSError, subprocess.CalledProcessError, ValueError) as exc:
        print(f"Content guard failed: {exc}", file=sys.stderr)
        return 2

    for failure in failures:
        print(f"Blocked: {failure}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
