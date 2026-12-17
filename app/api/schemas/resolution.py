from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, model_validator

from app.db.models.action_previews import ActionType, EligibilityDecision, PreviewStatus
from app.db.models.action_requests import ActionRequestStatus
from app.db.models.policy_versions import PolicyType


class PreviewRequest(BaseModel):
    action_type: ActionType
    item_id: UUID | None = None

    @model_validator(mode="after")
    def check_item_scope(self) -> "PreviewRequest":
        if self.action_type == ActionType.CANCELLATION and self.item_id is not None:
            raise ValueError("Cancellation cannot specify an item")
        if self.action_type != ActionType.CANCELLATION and self.item_id is None:
            raise ValueError("Return and replacement require an item_id")
        return self


class PolicyReference(BaseModel):
    policy_type: PolicyType
    version: str
    source: str


class PreviewSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    status: PreviewStatus
    expires_at: datetime


class DecisionResponse(BaseModel):
    decision: EligibilityDecision
    reason_codes: list[str]
    supporting_facts: dict[str, Any]
    policy: PolicyReference | None
    preview: PreviewSummary | None


class PreviewResponse(BaseModel):
    id: UUID
    order_id: UUID
    item_id: UUID | None
    action_type: ActionType
    decision: EligibilityDecision
    reason_codes: list[str]
    supporting_facts: dict[str, Any]
    policy: PolicyReference
    status: PreviewStatus
    created_at: datetime
    expires_at: datetime


class ActionRequestResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    preview_id: UUID
    order_id: UUID
    item_id: UUID | None
    action_type: ActionType
    status: ActionRequestStatus
    confirmed_at: datetime
    completed_at: datetime | None
