# NGO-27: Purchase Order Commitment Tracking

## Status

Proposed on branch `feat/ngo-27-po-commitment-tracking`; not merged. Builds on
[NGO-25](ngo-25-atomic-grant-budget-reservation.md) and
[NGO-26](ngo-26-po-confirmation-reservation.md). Payment tracking and automatic bill attribution
are out of scope.

## Scope

When a purchase order linked to an expense request is confirmed (`purchase` or `done`), the system
creates one `ngo.funding.commitment` per product line. The commitment's budget line is the one on
the request's reservation; users never choose it. A line added after confirmation gets its
commitment when it is created. Price and quantity changes flow through the commitment's computed
amounts, and the NGO-26 constraint still caps the order total at the reserved amount.

Conversion repeats safely: lines that already have a commitment are skipped, the work runs under
the allocation lock shared with confirmation and release, and `UNIQUE(purchase_line_id)` is the
database backstop.

## Reconciliation tolerance

Commitments round tax per line while the order's `amount_total` rounds tax on the whole order,
so their sum may differ from `amount_total` by at most one currency unit per line. Commitments
never exceed what NGO-26 already capped at the reserved amount. This tolerance is accepted and
covered by a test.

## No double counting

`ngo.funding.reservation.open_amount` (stored) is what a reservation still blocks:

| Situation | `open_amount` |
|---|---|
| No confirmed order carries the request | the reserved amount, less any billed amount |
| A confirmed order has commitments for the request | 0, the commitments carry the exposure |
| Reservation released | 0 |

Budget availability sums `open_amount`, not `amount`. This supersedes the NGO-26 sentence that
the difference stays reserved: a USD 800 order against a USD 1,000 reservation blocks USD 800 and
frees USD 200. If the order is cancelled, the reservation blocks its amount again, minus anything
already billed, so billed money is never counted as both actual and reserved.

Only outstanding commitments count (`open_amount` of the commitment). A Funding Approver releases
only the unconsumed part through the existing release and close actions.

## Replacement orders after partial billing

An order's confirmation check also counts amounts already billed on earlier orders of the same
request, so a replacement RFQ may only use the reservation's unbilled balance.

## Security

Confirmation is authorized by NGO-26. Creating commitments stays a system step: the narrow
`sudo()` reads the reservation of the linked requests and creates commitments whose budget line
comes from that reservation. Direct commitment creation by users remains denied.

## Upgrade and rollback

Schema: new stored column `open_amount` on `ngo.funding.reservation` (addon versions
`ngo_expenses` 20.0.1.4.0 and `ngo_procurement` 20.0.1.5.0). Existing rows compute to their
amount. The `ngo_procurement` post-migration script creates commitments for orders confirmed
under NGO-26. Back up the database and filestore together before upgrading a persistent
database. Reverting code leaves the column and commitments in place; restore the backup for a
full rollback.
