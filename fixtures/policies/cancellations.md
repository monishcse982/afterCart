An Aftercart order can be cancelled before shipping.
The order status controls the automated decision.

| Current order status | Cancellation preview | What it means |
| --- | --- | --- |
| `placed` | Eligible | The order has not entered shipping. |
| `processing` | Eligible | The order has not entered shipping. |
| `shipped` | Ineligible | The order has entered shipping. |
| `delivered` | Ineligible | The order has reached the customer. |
| `cancelled` | Ineligible | The order is already cancelled. |

**Before you confirm**

1. Open the order.
2. Check its current status.
3. Request a cancellation preview.
4. Read the preview result.
5. Confirm an eligible preview.

> A preview does not cancel an order.
> The order changes only after confirmation succeeds.

**If the order status changes**

- A saved preview can become stale.
- A stale preview cannot cancel the order.
- A new preview uses the current order status.

**If the order has shipped**

Use shipment tracking to check its progress.
After delivery, use the item return policy where it applies.
