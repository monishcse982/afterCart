from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import HTTPException, status
from tortoise.expressions import F
from tortoise.transactions import in_transaction

from app.api.schemas.common import Page
from app.api.schemas.resolution import (
    ActionRequestResponse,
    DecisionResponse,
    PolicyReference,
    PreviewRequest,
    PreviewResponse,
    PreviewSummary,
)
from app.core.exceptions import ConflictError, ResourceNotFoundError
from app.db.models.action_previews import (
    ActionPreview,
    ActionType,
    EligibilityDecision,
    PreviewStatus,
)
from app.db.models.action_requests import ActionRequest, ActionRequestStatus
from app.db.models.audit_events import AuditEvent
from app.db.models.customers import Customer
from app.db.models.order_items import OrderItem, OrderItemStatus
from app.db.models.orders import Order, OrderStatus
from app.db.models.policy_versions import PolicyType, PolicyVersion
from app.db.repository.order import OrderRepository
from app.db.repository.policy import PolicyRepository
from app.db.repository.resolution import ResolutionRepository


class ResolutionService:
    def __init__(
        self,
        order_repository: OrderRepository,
        resolution_repository: ResolutionRepository,
        policy_repository: PolicyRepository,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.order_repository = order_repository
        self.resolution_repository = resolution_repository
        self.policy_repository = policy_repository
        self.clock = clock or (lambda: datetime.now(UTC))

    async def _policy_reference(self, version: PolicyVersion) -> PolicyReference | None:
        documents = await self.policy_repository.get_documents(version.id)
        if not documents:
            return None
        return PolicyReference(
            policy_type=version.policy_type,
            version=version.version,
            source=documents[0].source,
        )

    def _evaluate(
        self,
        order: Order,
        item: OrderItem | None,
        action_type: ActionType,
        version: PolicyVersion,
        now: datetime,
    ) -> tuple[EligibilityDecision, list[str], dict[str, str]]:
        facts = {"order_status": str(order.status)}
        if not isinstance(version.rule_config, dict):
            return EligibilityDecision.INDETERMINATE, ["invalid_policy_rule"], facts
        if action_type == ActionType.CANCELLATION:
            allowed = version.rule_config.get("allowed_statuses")
            if not isinstance(allowed, list) or not all(
                isinstance(value, str) for value in allowed
            ):
                return EligibilityDecision.INDETERMINATE, ["invalid_policy_rule"], facts
            if not allowed or not set(allowed) <= {
                OrderStatus.PLACED.value,
                OrderStatus.PROCESSING.value,
            }:
                return EligibilityDecision.INDETERMINATE, ["invalid_policy_rule"], facts
            if str(order.status) in allowed:
                return EligibilityDecision.ELIGIBLE, ["order_cancellable"], facts
            return EligibilityDecision.INELIGIBLE, ["order_not_cancellable"], facts

        if item is None:
            return EligibilityDecision.INDETERMINATE, ["item_missing"], facts
        facts["item_status"] = str(item.status)
        if item.status != OrderItemStatus.DELIVERED:
            return EligibilityDecision.INELIGIBLE, ["item_not_delivered"], facts
        if item.delivered_on is None:
            return EligibilityDecision.INDETERMINATE, ["delivery_date_missing"], facts
        facts["delivered_on"] = item.delivered_on.isoformat()
        today = now.date()
        facts["evaluated_on"] = today.isoformat()
        if item.delivered_on > today:
            return EligibilityDecision.INDETERMINATE, ["future_delivery_date"], facts
        window = version.rule_config.get("window_days")
        if isinstance(window, bool) or not isinstance(window, int) or window < 0:
            return EligibilityDecision.INDETERMINATE, ["invalid_policy_rule"], facts
        try:
            deadline = item.delivered_on + timedelta(days=window)
        except OverflowError:
            return EligibilityDecision.INDETERMINATE, ["invalid_policy_rule"], facts
        facts["deadline_on"] = deadline.isoformat()
        if today <= deadline:
            return EligibilityDecision.ELIGIBLE, ["within_policy_window"], facts
        return EligibilityDecision.INELIGIBLE, ["policy_window_expired"], facts

    async def create_preview(
        self, customer: Customer, order_id: UUID, request: PreviewRequest
    ) -> DecisionResponse:
        order = await self.order_repository.get_order(customer.id, order_id)
        if order is None:
            raise ResourceNotFoundError(resource="order", identifier=str(order_id))
        item = None
        if request.item_id is not None:
            item = await self.order_repository.get_item(order_id, request.item_id)
            if item is None:
                raise ResourceNotFoundError(
                    resource="order_item", identifier=str(request.item_id)
                )
        now = self.clock()
        policy_type = {
            ActionType.RETURN: PolicyType.RETURN,
            ActionType.REPLACEMENT: PolicyType.DAMAGED_ITEM,
            ActionType.CANCELLATION: PolicyType.CANCELLATION,
        }[request.action_type]
        version = await self.policy_repository.get_current(policy_type, now)
        if version is None:
            return DecisionResponse(
                decision=EligibilityDecision.INDETERMINATE,
                reason_codes=["policy_unavailable"],
                supporting_facts={},
                policy=None,
                preview=None,
            )
        reference = await self._policy_reference(version)
        if reference is None:
            return DecisionResponse(
                decision=EligibilityDecision.INDETERMINATE,
                reason_codes=["policy_source_unavailable"],
                supporting_facts={},
                policy=None,
                preview=None,
            )
        decision, reasons, facts = self._evaluate(
            order, item, request.action_type, version, now
        )
        if decision == EligibilityDecision.ELIGIBLE and (
            await self.resolution_repository.has_active_request(
                order.id, request.action_type, request.item_id
            )
        ):
            decision = EligibilityDecision.INELIGIBLE
            reasons = ["active_request_exists"]
        preview = None
        if decision == EligibilityDecision.ELIGIBLE:
            record = await ActionPreview.create(
                customer_id=customer.id,
                order_id=order.id,
                item_id=request.item_id,
                policy_version_id=version.id,
                action_type=request.action_type,
                decision=decision,
                reason_codes=reasons,
                supporting_facts=facts,
                order_version=order.version,
                item_version=item.version if item else None,
                status=PreviewStatus.PENDING,
                expires_at=now + timedelta(minutes=15),
            )
            preview = PreviewSummary.model_validate(record)
        return DecisionResponse(
            decision=decision,
            reason_codes=reasons,
            supporting_facts=facts,
            policy=reference,
            preview=preview,
        )

    async def get_preview(
        self, customer: Customer, preview_id: UUID
    ) -> PreviewResponse:
        preview = await self.resolution_repository.get_preview(customer.id, preview_id)
        if preview is None:
            raise ResourceNotFoundError(resource="preview", identifier=str(preview_id))
        version = await preview.policy_version
        reference = await self._policy_reference(version)
        if reference is None:
            raise ResourceNotFoundError(resource="policy", identifier=str(version.id))
        status = preview.status
        if status == PreviewStatus.PENDING and preview.expires_at <= self.clock():
            status = PreviewStatus.EXPIRED
        return PreviewResponse(
            id=preview.id,
            order_id=preview.order_id,
            item_id=preview.item_id,
            action_type=preview.action_type,
            decision=preview.decision,
            reason_codes=preview.reason_codes,
            supporting_facts=preview.supporting_facts,
            policy=reference,
            status=status,
            created_at=preview.created_at,
            expires_at=preview.expires_at,
        )

    async def get_order_action_requests(
        self, customer: Customer, order_id: UUID, limit: int, offset: int
    ) -> Page[ActionRequestResponse]:
        order = await self.order_repository.get_order(customer.id, order_id)
        if order is None:
            raise ResourceNotFoundError(resource="order", identifier=str(order_id))
        requests, total = await self.resolution_repository.get_order_action_requests(
            customer.id, order_id, limit, offset
        )
        return Page[ActionRequestResponse](
            items=[ActionRequestResponse.model_validate(item) for item in requests],
            total=total,
            limit=limit,
            offset=offset,
            has_more=offset + len(requests) < total,
        )

    async def get_action_request(
        self, customer: Customer, request_id: UUID
    ) -> ActionRequestResponse:
        request = await self.resolution_repository.get_action_request(
            customer.id, request_id
        )
        if request is None:
            raise ResourceNotFoundError(
                resource="action_request", identifier=str(request_id)
            )
        return ActionRequestResponse.model_validate(request)

    async def confirm_preview(
        self, customer: Customer, preview_id: UUID, idempotency_key: str
    ) -> tuple[ActionRequestResponse, bool]:
        async with in_transaction() as connection:
            # Serialize confirmations for this customer, including key reuse on
            # different orders. The database uniqueness constraints remain the guard.
            active_customer = await Customer.select_for_update(
                using_db=connection
            ).get_or_none(id=customer.id, is_deleted=False)
            if active_customer is None:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Customer account is unavailable",
                )
            replay = (
                await ActionRequest.filter(
                    customer_id=customer.id,
                    idempotency_key=idempotency_key,
                )
                .using_db(connection)
                .first()
            )
            if replay is not None:
                if replay.preview_id != preview_id:
                    raise ConflictError("Idempotency key belongs to another preview")
                return ActionRequestResponse.model_validate(replay), False

            preview = await ActionPreview.get_or_none(
                id=preview_id,
                customer_id=customer.id,
                is_deleted=False,
                order__is_deleted=False,
                using_db=connection,
            )
            if preview is None:
                raise ResourceNotFoundError(
                    resource="preview", identifier=str(preview_id)
                )
            order = await Order.select_for_update(using_db=connection).get_or_none(
                id=preview.order_id, customer_id=customer.id, is_deleted=False
            )
            if order is None:
                raise ResourceNotFoundError(
                    resource="preview", identifier=str(preview_id)
                )
            preview = await ActionPreview.select_for_update(
                using_db=connection
            ).get_or_none(id=preview_id, customer_id=customer.id, is_deleted=False)
            if preview is None:
                raise ResourceNotFoundError(
                    resource="preview", identifier=str(preview_id)
                )
            now = self.clock()
            if preview.status != PreviewStatus.PENDING or preview.expires_at <= now:
                raise ConflictError("Preview is no longer pending")
            if order.version != preview.order_version:
                raise ConflictError("Order changed after the preview")

            item = None
            if preview.item_id is not None:
                item_query = OrderItem.select_for_update(using_db=connection)
                item = await item_query.get_or_none(
                    id=preview.item_id, order_id=order.id, is_deleted=False
                )
                if item is None or item.version != preview.item_version:
                    raise ConflictError("Item changed after the preview")
            policy_type = {
                ActionType.RETURN: PolicyType.RETURN,
                ActionType.REPLACEMENT: PolicyType.DAMAGED_ITEM,
                ActionType.CANCELLATION: PolicyType.CANCELLATION,
            }[preview.action_type]
            version = await self.policy_repository.get_current(
                policy_type, now, using_db=connection
            )
            if version is None or version.id != preview.policy_version_id:
                raise ConflictError("Applicable policy changed after the preview")
            decision, _, fresh_facts = self._evaluate(
                order, item, preview.action_type, version, now
            )
            if decision != EligibilityDecision.ELIGIBLE:
                raise ConflictError("Action is no longer eligible")
            if fresh_facts != preview.supporting_facts:
                raise ConflictError("Order facts changed after the preview")
            if (
                await ActionRequest.filter(
                    order_id=order.id,
                    item_id=preview.item_id,
                    action_type=preview.action_type,
                    status__in=[
                        ActionRequestStatus.PENDING,
                        ActionRequestStatus.SUCCEEDED,
                        ActionRequestStatus.UNKNOWN,
                    ],
                )
                .using_db(connection)
                .exists()
            ):
                raise ConflictError("An active request already exists")

            if preview.action_type == ActionType.CANCELLATION:
                changed = (
                    await Order.filter(
                        id=order.id,
                        customer_id=customer.id,
                        version=preview.order_version,
                        is_deleted=False,
                    )
                    .using_db(connection)
                    .update(
                        status=OrderStatus.CANCELLED,
                        version=F("version") + 1,
                        updated_at=now,
                    )
                )
                if changed != 1:
                    raise ConflictError("Order changed after the preview")

            request = await ActionRequest.create(
                preview_id=preview.id,
                customer_id=customer.id,
                order_id=order.id,
                item_id=preview.item_id,
                action_type=preview.action_type,
                status=ActionRequestStatus.SUCCEEDED,
                idempotency_key=idempotency_key,
                confirmed_at=now,
                completed_at=now,
                using_db=connection,
            )
            changed = (
                await ActionPreview.filter(
                    id=preview.id,
                    customer_id=customer.id,
                    status=PreviewStatus.PENDING,
                )
                .using_db(connection)
                .update(status=PreviewStatus.CONSUMED)
            )
            if changed != 1:
                raise ConflictError("Preview is no longer pending")
            await AuditEvent.create(
                customer_id=customer.id,
                order_id=order.id,
                preview_id=preview.id,
                action_request_id=request.id,
                event_type="action_confirmed",
                occurred_at=now,
                details={"action_type": str(preview.action_type)},
                using_db=connection,
            )
            return ActionRequestResponse.model_validate(request), True

    async def reject_preview(
        self, customer: Customer, preview_id: UUID
    ) -> PreviewResponse:
        async with in_transaction() as connection:
            preview = await ActionPreview.select_for_update(
                using_db=connection
            ).get_or_none(
                id=preview_id,
                customer_id=customer.id,
                is_deleted=False,
                order__is_deleted=False,
            )
            if preview is None:
                raise ResourceNotFoundError(
                    resource="preview", identifier=str(preview_id)
                )
            now = self.clock()
            if preview.status != PreviewStatus.PENDING or preview.expires_at <= now:
                raise ConflictError("Preview is no longer pending")
            changed = (
                await ActionPreview.filter(
                    id=preview.id,
                    status=PreviewStatus.PENDING,
                )
                .using_db(connection)
                .update(status=PreviewStatus.REJECTED)
            )
            if changed != 1:
                raise ConflictError("Preview is no longer pending")
            await AuditEvent.create(
                customer_id=customer.id,
                order_id=preview.order_id,
                preview_id=preview.id,
                event_type="preview_rejected",
                occurred_at=now,
                using_db=connection,
            )
        return await self.get_preview(customer, preview_id)
