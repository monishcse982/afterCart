from uuid import UUID

from app.db.models.action_previews import ActionPreview, ActionType
from app.db.models.action_requests import ActionRequest, ActionRequestStatus


class ResolutionRepository:
    @staticmethod
    async def get_preview(customer_id: UUID, preview_id: UUID) -> ActionPreview | None:
        return await ActionPreview.get_or_none(
            id=preview_id,
            customer_id=customer_id,
            is_deleted=False,
            order__is_deleted=False,
        )

    @staticmethod
    async def has_active_request(
        order_id: UUID, action_type: ActionType, item_id: UUID | None
    ) -> bool:
        return await ActionRequest.filter(
            order_id=order_id,
            item_id=item_id,
            action_type=action_type,
            status__in=[
                ActionRequestStatus.PENDING,
                ActionRequestStatus.SUCCEEDED,
                ActionRequestStatus.UNKNOWN,
            ],
        ).exists()

    @staticmethod
    async def get_action_request(
        customer_id: UUID, request_id: UUID
    ) -> ActionRequest | None:
        return await ActionRequest.get_or_none(
            id=request_id,
            customer_id=customer_id,
            is_deleted=False,
            order__is_deleted=False,
        )

    @staticmethod
    async def get_order_action_requests(
        customer_id: UUID, order_id: UUID, limit: int, offset: int
    ) -> tuple[list[ActionRequest], int]:
        query = ActionRequest.filter(
            customer_id=customer_id,
            order_id=order_id,
            is_deleted=False,
        )
        total = await query.count()
        requests = (
            await query.order_by("-confirmed_at", "-id").offset(offset).limit(limit)
        )
        return requests, total
