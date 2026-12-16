"""Validate reviewed Markdown, then publish complete policy versions."""

import argparse
import asyncio
import hashlib
import json
import logging
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from markdown_it import MarkdownIt
from markdown_it.tree import SyntaxTreeNode
from tortoise.transactions import in_transaction

from app.core.log_config import setup_logging
from app.db.models.ingestion_runs import IngestionRun, IngestionStatus
from app.db.models.orders import OrderStatus
from app.db.models.policy_documents import PolicyDocument
from app.db.models.policy_passages import PolicyPassage
from app.db.models.policy_versions import PolicyType, PolicyVersion
from app.db.session import close_db, init_db

logger = logging.getLogger(__name__)
ALLOWED_BLOCKS = {
    "paragraph",
    "bullet_list",
    "ordered_list",
    "blockquote",
    "table",
    "fence",
    "code_block",
}
MAX_BLOCK_CHARS = 12000
PUBLICATION_LOCK = 681274309  # Shared by every invocation of this publisher.


@dataclass(frozen=True)
class PassageInput:
    ordinal: int
    heading_path: tuple[str, ...]
    block_type: str
    text: str
    start_line: int
    end_line: int
    content_hash: str


@dataclass(frozen=True)
class PolicyInput:
    policy_type: PolicyType
    version: str
    title: str
    source: str
    content: str
    content_hash: str
    effective_from: datetime
    rule_config: dict
    passages: tuple[PassageInput, ...]


def digest(value: str | bytes) -> str:
    return hashlib.sha256(
        value.encode("utf-8") if isinstance(value, str) else value
    ).hexdigest()


def parse_passages(content: str) -> tuple[PassageInput, ...]:
    """Keep each top-level content block intact and retain its source lines."""
    tree = SyntaxTreeNode(MarkdownIt("commonmark").enable("table").parse(content))
    lines = content.splitlines(keepends=True)
    headings: list[str] = []
    passages: list[PassageInput] = []
    for node in tree.children:
        if node.map is None:
            raise ValueError(f"Markdown block {node.type} has no source range")
        start, end = node.map  # Zero-based, end-exclusive.
        if node.type == "heading":
            level = int(node.tag[1:])
            heading = "".join(
                child.content for child in node.children if child.type == "inline"
            ).strip()
            if not heading:
                raise ValueError(f"Empty heading at line {start + 1}")
            headings = headings[: level - 1] + [heading]
            continue
        if node.type not in ALLOWED_BLOCKS:
            raise ValueError(
                f"Unsupported Markdown block {node.type} at line {start + 1}"
            )
        raw = "".join(lines[start:end]).strip()
        if not raw:
            continue
        if len(raw) > MAX_BLOCK_CHARS:
            raise ValueError(
                f"Markdown block at line {start + 1} "
                f"exceeds {MAX_BLOCK_CHARS} characters"
            )
        text = (" / ".join(headings) + "\n" if headings else "") + raw
        passages.append(
            PassageInput(
                len(passages),
                tuple(headings),
                node.type,
                text,
                start + 1,
                end,
                digest(text),
            )
        )
    if not passages:
        raise ValueError("Policy document has no searchable content")
    return tuple(passages)


def load_manifest(path: Path) -> tuple[str, tuple[PolicyInput, ...]]:
    path = path.resolve(strict=True)
    raw_manifest = path.read_bytes()
    entries = json.loads(raw_manifest)
    if not isinstance(entries, list) or not entries:
        raise ValueError("Manifest must contain a nonempty policy list")
    policies: list[PolicyInput] = []
    seen: set[PolicyType] = set()
    fingerprints = [digest(raw_manifest)]
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Each manifest entry must be an object")
        policy_type = PolicyType(entry["policy_type"])
        if policy_type in seen:
            raise ValueError(f"Duplicate policy type: {policy_type}")
        seen.add(policy_type)
        version = entry["version"]
        title = entry["title"]
        source = entry["source"]
        rule_config = entry["rule_config"]
        if not all(isinstance(v, str) and v.strip() for v in (version, title, source)):
            raise ValueError(f"Missing version, title, or source for {policy_type}")
        if not isinstance(rule_config, dict) or not rule_config:
            raise ValueError(f"Missing rule_config for {policy_type}")
        if policy_type == PolicyType.CANCELLATION:
            allowed = rule_config.get("allowed_statuses")
            if (
                not isinstance(allowed, list)
                or not allowed
                or not all(isinstance(item, str) for item in allowed)
                or not set(allowed)
                <= {
                    OrderStatus.PLACED.value,
                    OrderStatus.PROCESSING.value,
                }
            ):
                raise ValueError("Invalid cancellation allowed_statuses")
        else:
            window = rule_config.get("window_days")
            if isinstance(window, bool) or not isinstance(window, int) or window < 0:
                raise ValueError(f"Invalid {policy_type} window_days")
        effective_from = datetime.fromisoformat(
            entry["effective_from"].replace("Z", "+00:00")
        )
        if effective_from.tzinfo is None:
            raise ValueError(
                f"effective_from must include a timezone for {policy_type}"
            )
        effective_from = effective_from.astimezone(UTC)
        document_path = (path.parent / entry["file"]).resolve(strict=True)
        if not document_path.is_relative_to(path.parent) or not document_path.is_file():
            raise ValueError(
                f"Policy file must stay within manifest directory: {entry['file']}"
            )
        content = document_path.read_text(encoding="utf-8").strip() + "\n"
        fingerprints.append(digest(content))
        policies.append(
            PolicyInput(
                policy_type,
                version,
                title,
                source,
                content,
                digest(content),
                effective_from,
                rule_config,
                parse_passages(content),
            )
        )
    return digest("".join(fingerprints)), tuple(policies)


async def _publish_one(policy: PolicyInput, connection) -> tuple[int, int, UUID]:
    version = await PolicyVersion.get_or_none(
        policy_type=policy.policy_type, version=policy.version, using_db=connection
    )
    if version is None:
        prior = (
            await PolicyVersion.filter(
                policy_type=policy.policy_type, is_published=True, is_deleted=False
            )
            .using_db(connection)
            .order_by("-effective_from")
            .first()
        )
        if prior is not None:
            if prior.effective_from >= policy.effective_from:
                raise ValueError(
                    f"New {policy.policy_type} version must start after "
                    "the latest published version"
                )
            if (
                prior.effective_until is not None
                and prior.effective_until > policy.effective_from
            ):
                raise ValueError(
                    f"Existing {policy.policy_type} range overlaps the new version"
                )
            if prior.effective_until is None:
                prior.effective_until = policy.effective_from
                await prior.save(using_db=connection, update_fields=["effective_until"])
        version = await PolicyVersion.create(
            policy_type=policy.policy_type,
            version=policy.version,
            rule_config=policy.rule_config,
            effective_from=policy.effective_from,
            is_published=False,
            using_db=connection,
        )
        created = True
    else:
        created = False
        if (
            version.rule_config != policy.rule_config
            or version.effective_from != policy.effective_from
            or version.is_deleted
            or not version.is_published
        ):
            raise ValueError(
                f"Existing {policy.policy_type}/{policy.version} metadata differs"
            )

    document = await PolicyDocument.get_or_none(
        policy_version_id=version.id, using_db=connection
    )
    if document is None:
        if not created:
            raise ValueError(
                f"Existing {policy.policy_type}/{policy.version} has no document"
            )
        document = await PolicyDocument.create(
            policy_version_id=version.id,
            source=policy.source,
            title=policy.title,
            content=policy.content,
            content_hash=policy.content_hash,
            using_db=connection,
        )
    elif (
        document.source != policy.source
        or document.title != policy.title
        or document.content != policy.content
        or document.content_hash != policy.content_hash
        or document.is_deleted
    ):
        raise ValueError(
            f"Existing {policy.policy_type}/{policy.version} document differs"
        )

    existing = (
        await PolicyPassage.filter(policy_document_id=document.id)
        .using_db(connection)
        .order_by("ordinal")
    )
    if existing and len(existing) != len(policy.passages):
        raise ValueError(
            f"Existing {policy.policy_type}/{policy.version} passage count differs"
        )
    inserted = 0
    for passage in policy.passages:
        passage_id = uuid5(
            NAMESPACE_URL, f"aftercart/passage/{document.id}/{passage.ordinal}"
        )
        if existing:
            saved = existing[passage.ordinal]
            if (
                saved.id != passage_id
                or saved.ordinal != passage.ordinal
                or saved.heading_path != list(passage.heading_path)
                or saved.block_type != passage.block_type
                or saved.text != passage.text
                or saved.content_hash != passage.content_hash
                or saved.start_line != passage.start_line
                or saved.end_line != passage.end_line
                or saved.is_deleted
            ):
                raise ValueError(
                    f"Existing {policy.policy_type}/{policy.version} passage differs"
                )
        else:
            await PolicyPassage.create(
                id=passage_id,
                policy_document_id=document.id,
                ordinal=passage.ordinal,
                heading_path=list(passage.heading_path),
                block_type=passage.block_type,
                text=passage.text,
                content_hash=passage.content_hash,
                start_line=passage.start_line,
                end_line=passage.end_line,
                using_db=connection,
            )
            inserted += 1
    if created:
        version.is_published = True
        await version.save(using_db=connection, update_fields=["is_published"])
    return inserted, len(policy.passages) - inserted, version.id


async def ingest(manifest: Path, image_version: str | None = None) -> UUID:
    await init_db()
    try:
        run = await IngestionRun.create(
            id=uuid4(),
            manifest_hash=digest(
                manifest.read_bytes() if manifest.is_file() else str(manifest)
            ),
            image_version=image_version,
            status=IngestionStatus.RUNNING,
        )
        try:
            manifest_hash, policies = load_manifest(manifest)
            run.manifest_hash = manifest_hash
            await run.save(update_fields=["manifest_hash"])
            inserted = unchanged = 0
            version_ids: list[str] = []
            async with in_transaction() as connection:
                if connection.capabilities.dialect != "postgres":
                    raise RuntimeError("Policy publication requires PostgreSQL")
                await connection.execute_query(
                    f"SELECT pg_advisory_xact_lock({PUBLICATION_LOCK})"
                )
                for policy in policies:
                    new_count, old_count, version_id = await _publish_one(
                        policy, connection
                    )
                    inserted += new_count
                    unchanged += old_count
                    version_ids.append(str(version_id))
            run.status = IngestionStatus.SUCCEEDED
            run.finished_at = datetime.now(UTC)
            run.inserted_count = inserted
            run.unchanged_count = unchanged
            run.published_version_ids = version_ids
            await run.save()
            logger.info(
                "Policy ingestion succeeded run_id=%s inserted=%s unchanged=%s",
                run.id,
                inserted,
                unchanged,
            )
            return run.id
        except Exception as error:
            run.status = IngestionStatus.FAILED
            run.finished_at = datetime.now(UTC)
            run.error_code = type(error).__name__
            await run.save()
            logger.exception(
                "Policy ingestion failed run_id=%s error_code=%s",
                run.id,
                run.error_code,
            )
            raise
    finally:
        await close_db()


def main() -> None:
    setup_logging()
    parser = argparse.ArgumentParser(
        description="Validate and publish reviewed policy Markdown"
    )
    parser.add_argument(
        "--manifest", type=Path, default=Path("fixtures/policies/manifest.json")
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Parse without database writes"
    )
    args = parser.parse_args()
    if args.dry_run:
        manifest_hash, policies = load_manifest(args.manifest)
        print(
            json.dumps(
                {
                    "manifest_hash": manifest_hash,
                    "policies": [
                        {
                            "policy_type": p.policy_type.value,
                            "version": p.version,
                            "passages": len(p.passages),
                        }
                        for p in policies
                    ],
                },
                indent=2,
            )
        )
    else:
        run_id = asyncio.run(ingest(args.manifest, os.getenv("IMAGE_VERSION")))
        print(json.dumps({"run_id": str(run_id), "status": "succeeded"}))


if __name__ == "__main__":
    main()
