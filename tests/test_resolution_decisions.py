"""Decision rules that can run without a database or Cognito."""

import unittest
from datetime import UTC, date, datetime

from pydantic import ValidationError

from app.api.schemas.resolution import PreviewRequest
from app.api.services.resolution import ResolutionService
from app.db.models.action_previews import ActionType, EligibilityDecision
from app.db.models.order_items import OrderItem, OrderItemStatus
from app.db.models.orders import Order, OrderStatus
from app.db.models.policy_versions import PolicyType, PolicyVersion

NOW = datetime(2026, 12, 16, 12, tzinfo=UTC)


class DecisionRulesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.service = ResolutionService(None, None, None)

    def evaluate(
        self,
        action: ActionType,
        *,
        order_status: OrderStatus = OrderStatus.DELIVERED,
        item_status: OrderItemStatus = OrderItemStatus.DELIVERED,
        delivered_on: date | None = date(2026, 12, 1),
        rule: dict | None = None,
    ) -> tuple[EligibilityDecision, list[str], dict[str, str]]:
        order = Order(status=order_status, version=1)
        item = (
            None
            if action == ActionType.CANCELLATION
            else OrderItem(status=item_status, delivered_on=delivered_on, version=1)
        )
        policy_type = (
            PolicyType.CANCELLATION
            if action == ActionType.CANCELLATION
            else PolicyType.RETURN
        )
        config = rule or (
            {"allowed_statuses": ["placed", "processing"]}
            if action == ActionType.CANCELLATION
            else {"window_days": 30 if action == ActionType.RETURN else 7}
        )
        policy = PolicyVersion(
            policy_type=policy_type,
            version="test",
            rule_config=config,
            effective_from=NOW,
        )
        return self.service._evaluate(order, item, action, policy, NOW)

    def test_return_window_is_inclusive_on_day_30(self) -> None:
        decision, reasons, facts = self.evaluate(
            ActionType.RETURN, delivered_on=date(2026, 11, 16)
        )
        self.assertEqual(decision, EligibilityDecision.ELIGIBLE)
        self.assertEqual(reasons, ["within_policy_window"])
        self.assertEqual(facts["deadline_on"], "2026-12-16")

    def test_return_expires_after_day_30(self) -> None:
        decision, reasons, _ = self.evaluate(
            ActionType.RETURN, delivered_on=date(2026, 11, 15)
        )
        self.assertEqual(decision, EligibilityDecision.INELIGIBLE)
        self.assertEqual(reasons, ["policy_window_expired"])

    def test_replacement_window_is_inclusive_on_day_7(self) -> None:
        decision, _, _ = self.evaluate(
            ActionType.REPLACEMENT, delivered_on=date(2026, 12, 9)
        )
        self.assertEqual(decision, EligibilityDecision.ELIGIBLE)
        decision, _, _ = self.evaluate(
            ActionType.REPLACEMENT, delivered_on=date(2026, 12, 8)
        )
        self.assertEqual(decision, EligibilityDecision.INELIGIBLE)

    def test_missing_delivery_date_is_indeterminate(self) -> None:
        decision, reasons, _ = self.evaluate(ActionType.RETURN, delivered_on=None)
        self.assertEqual(decision, EligibilityDecision.INDETERMINATE)
        self.assertEqual(reasons, ["delivery_date_missing"])

    def test_item_must_be_delivered(self) -> None:
        decision, reasons, _ = self.evaluate(
            ActionType.RETURN, item_status=OrderItemStatus.SHIPPED
        )
        self.assertEqual(decision, EligibilityDecision.INELIGIBLE)
        self.assertEqual(reasons, ["item_not_delivered"])

    def test_future_delivery_date_is_indeterminate(self) -> None:
        decision, reasons, _ = self.evaluate(
            ActionType.RETURN, delivered_on=date(2026, 12, 17)
        )
        self.assertEqual(decision, EligibilityDecision.INDETERMINATE)
        self.assertEqual(reasons, ["future_delivery_date"])

    def test_cancellation_requires_allowed_order_status(self) -> None:
        for status in (OrderStatus.PLACED, OrderStatus.PROCESSING):
            with self.subTest(status=status):
                decision, _, _ = self.evaluate(
                    ActionType.CANCELLATION, order_status=status
                )
                self.assertEqual(decision, EligibilityDecision.ELIGIBLE)
        decision, reasons, _ = self.evaluate(
            ActionType.CANCELLATION, order_status=OrderStatus.SHIPPED
        )
        self.assertEqual(decision, EligibilityDecision.INELIGIBLE)
        self.assertEqual(reasons, ["order_not_cancellable"])

    def test_invalid_policy_rule_fails_closed(self) -> None:
        for rule in ({"window_days": -1}, {"window_days": True}):
            with self.subTest(rule=rule):
                decision, reasons, _ = self.evaluate(ActionType.RETURN, rule=rule)
                self.assertEqual(decision, EligibilityDecision.INDETERMINATE)
                self.assertEqual(reasons, ["invalid_policy_rule"])

    def test_preview_request_enforces_item_scope(self) -> None:
        for request in (
            {"action_type": "return"},
            {"action_type": "replacement"},
            {
                "action_type": "cancellation",
                "item_id": "f80ed396-fd9c-4417-929f-8e58133063f0",
            },
        ):
            with self.subTest(request=request), self.assertRaises(ValidationError):
                PreviewRequest.model_validate(request)
