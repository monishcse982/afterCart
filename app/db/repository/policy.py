import json
from datetime import datetime
from uuid import UUID

from tortoise import Tortoise
from tortoise.backends.base.client import BaseDBAsyncClient
from tortoise.expressions import Q

from app.db.models.policy_documents import PolicyDocument
from app.db.models.policy_versions import PolicyType, PolicyVersion


class PolicyRepository:
    @staticmethod
    async def search_passages(
        query: str,
        now: datetime,
        policy_type: PolicyType | None = None,
        limit: int = 10,
        using_db: BaseDBAsyncClient | None = None,
    ) -> list[dict]:
        """Search only effective, published passages with citation fields."""
        if not query.strip() or not 1 <= limit <= 50:
            raise ValueError(
                "Query must be nonempty and limit must be between 1 and 50"
            )
        connection = (
            using_db if using_db is not None else Tortoise.get_connection("default")
        )
        _, rows = await connection.execute_query(
            """
            SELECT p.id, p.ordinal, p.heading_path, p.block_type, p.text,
                   p.start_line, p.end_line, d.id AS document_id,
                   d.title, d.source, v.id AS policy_version_id,
                   v.policy_type, v.version,
                   ts_rank(to_tsvector('english', p.text),
                           websearch_to_tsquery('english', $1)) AS rank
            FROM policy_passages p
            JOIN policy_documents d ON d.id = p.policy_document_id
            JOIN policy_versions v ON v.id = d.policy_version_id
            WHERE to_tsvector('english', p.text) @@ websearch_to_tsquery('english', $1)
              AND v.is_published AND NOT v.is_deleted
              AND NOT d.is_deleted AND NOT p.is_deleted
              AND v.effective_from <= $2
              AND (v.effective_until IS NULL OR v.effective_until > $2)
              AND ($3::text IS NULL OR v.policy_type = $3)
            ORDER BY rank DESC, v.policy_type, d.source, p.ordinal
            LIMIT $4
            """,
            [query, now, policy_type.value if policy_type else None, limit],
        )
        results = [dict(row) for row in rows]
        for result in results:
            if isinstance(result["heading_path"], str):
                result["heading_path"] = json.loads(result["heading_path"])
        return results

    @staticmethod
    async def get_current(
        policy_type: PolicyType,
        now: datetime,
        using_db: BaseDBAsyncClient | None = None,
    ) -> PolicyVersion | None:
        query = PolicyVersion.filter(
            Q(effective_until__isnull=True) | Q(effective_until__gt=now),
            policy_type=policy_type,
            effective_from__lte=now,
            is_published=True,
            is_deleted=False,
        )
        if using_db is not None:
            query = query.using_db(using_db)
        matches = await query.order_by("-effective_from", "-id").limit(2)
        return matches[0] if len(matches) == 1 else None

    @staticmethod
    async def get_documents(policy_version_id: UUID) -> list[PolicyDocument]:
        return await PolicyDocument.filter(
            policy_version_id=policy_version_id, is_deleted=False
        ).order_by("source", "id")
