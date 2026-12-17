**Damaged item replacement**

Use this guidance when a customer reports damage to a delivered item.
The customer report starts a review.
It does not prove the physical condition of the item.

**When can the customer request a replacement?**

A delivered item qualifies through seven calendar days after its delivery date.
The delivery date is day zero.
The automated preview uses the recorded delivery date.

**What should the customer do?**

1. Open the order and select the damaged item.
2. Request a replacement preview.
3. Read the preview result.
4. Confirm an eligible preview to create the request.

**What does the system record?**

- The request belongs to one order item.
- The request keeps the policy version used for its preview.
- The request remains visible through the action status API.

> A successful request is not a shipment notice.
> Aftercart does not send a replacement during this demonstration phase.

**What if the delivery date is absent?**

The preview cannot calculate the seven-day deadline.
Support must review the delivery record.

**What if the deadline passed?**

The automated preview marks the request ineligible.
Support can still explain the recorded dates.

**What if the item was never delivered?**

Use shipment support to check the delivery facts.
A replacement preview requires a delivered item.
