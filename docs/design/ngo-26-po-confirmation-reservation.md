# NGO-26: Purchase Order Confirmation Against a Reservation

## Scope

Final expense approval and its atomic reservation already ship in NGO-25
([contract](ngo-25-atomic-grant-budget-reservation.md)). NGO-26 connects that reservation to
procurement: a purchase order linked to an expense request may move to `purchase` or `done` only
when the reservation covers it. Commitment posting (NGO-27) and vendor billing are out of scope.

## Rules

A linked purchase order is confirmed (native `button_confirm`, `button_approve`, or a direct
`state` write) only if all of these hold, checked server-side while holding the allocation lock
that reservation release also takes:

- the expense request is `approved_pending_reservation` and its reservation is `reserved`;
- the order currency equals the reservation currency (no conversion is attempted);
- the order `amount_total`, including tax, does not exceed the reserved amount less any partial
  release ([NGO-30](ngo-30-reservation-release.md)).

The same check runs as a constraint on confirmed (`purchase` or `done`) linked orders, so raising a
line price or quantity, adding a line or changing the currency after confirmation is rejected too.

A failing check raises `ValidationError` and leaves the order in its previous state. An order
below the reserved amount confirms. Since [NGO-27](ngo-27-po-commitment-tracking.md) the order's
commitments replace the reservation's exposure, so the difference is no longer blocked.
Confirmation adds no new reservation state. A confirmed
order is active, so the reservation cannot be released until the order is cancelled; a cancelled
order frees the link for a replacement RFQ and keeps the reservation.

## Security

Only users who may write the order can confirm it; the reservation is read with a narrow `sudo()`
limited to the linked request IDs because Purchase Users cannot read reservations.

## Upgrade and rollback

No schema change and no data migration. Reverting the code restores the earlier block on
confirmation of linked orders.
