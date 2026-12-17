"""Print Markdown-it tokens without changing policy files or the database."""

import argparse
from pathlib import Path

from markdown_it import MarkdownIt
from markdown_it.token import Token

DEFAULT_DOCUMENT = (
    Path(__file__).resolve().parents[1] / "fixtures" / "policies" / "returns.md"
)


def source_lines(token: Token) -> str:
    if token.map is None:
        return "-"
    start, end = token.map
    return f"{start + 1}-{end}"


def content_preview(content: str, width: int = 90) -> str:
    one_line = " ".join(content.split())
    if len(one_line) > width:
        one_line = one_line[: width - 1] + "…"
    return repr(one_line)


def print_token(token: Token, *, index: str, show_children: bool) -> None:
    indent = "  " * token.level
    print(
        f"{index:>5} {indent}{token.type:<20} "
        f"tag={token.tag or '-':<6} "
        f"nesting={token.nesting:+d} "
        f"lines={source_lines(token):<8} "
        f"content={content_preview(token.content)}"
    )
    if show_children:
        for child_index, child in enumerate(token.children or []):
            print_token(
                child,
                index=f"{index}.{child_index}",
                show_children=False,
            )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "file",
        nargs="?",
        type=Path,
        default=DEFAULT_DOCUMENT,
        help="Markdown file to inspect (default: return policy)",
    )
    parser.add_argument(
        "--children",
        action="store_true",
        help="Show inline child tokens, such as text and emphasis",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=40,
        help="Show this many parsed tokens (default: 40; 0 shows all)",
    )
    args = parser.parse_args()
    if args.limit < 0:
        parser.error("--limit must be zero or greater")

    source = args.file.read_text(encoding="utf-8")
    tokens = MarkdownIt("commonmark").enable("table").parse(source)

    print(f"File: {args.file}")
    print(f"Parsed tokens: {len(tokens)}")
    print("Lines are one-based and inclusive; '-' means no source map.")
    visible_tokens = tokens if args.limit == 0 else tokens[: args.limit]
    for index, token in enumerate(visible_tokens):
        print_token(token, index=str(index), show_children=args.children)
    if len(visible_tokens) < len(tokens):
        print(
            f"Showing {len(visible_tokens)} of {len(tokens)} tokens; "
            "use --limit 0 for all."
        )


if __name__ == "__main__":
    main()
