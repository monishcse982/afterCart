from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.db.models.policy_versions import PolicyType


class PolicyDocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    title: str
    source: str
    content: str


class PolicyResponse(BaseModel):
    policy_type: PolicyType
    version: str
    effective_from: datetime
    effective_until: datetime | None
    documents: list[PolicyDocumentResponse]
