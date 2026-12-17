from collections.abc import Callable
from datetime import UTC, datetime

from app.api.schemas.policy import PolicyDocumentResponse, PolicyResponse
from app.core.exceptions import ResourceNotFoundError
from app.db.models.policy_versions import PolicyType
from app.db.repository.policy import PolicyRepository


class PolicyService:
    def __init__(
        self,
        policy_repository: PolicyRepository,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.policy_repository = policy_repository
        self.clock = clock or (lambda: datetime.now(UTC))

    async def get_current(self, policy_type: PolicyType) -> PolicyResponse:
        version = await self.policy_repository.get_current(policy_type, self.clock())
        if version is None:
            raise ResourceNotFoundError(resource="policy", identifier=policy_type.value)
        documents = await self.policy_repository.get_documents(version.id)
        if not documents:
            raise ResourceNotFoundError(resource="policy", identifier=policy_type.value)
        return PolicyResponse(
            policy_type=version.policy_type,
            version=version.version,
            effective_from=version.effective_from,
            effective_until=version.effective_until,
            documents=[PolicyDocumentResponse.model_validate(doc) for doc in documents],
        )
