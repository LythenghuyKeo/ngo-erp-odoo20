# NGO-25: Atomic Grant Budget Reservation

## Scope and lifecycle

Final Grant Approver approval reserves the expense amount against exactly one approved budget
line for the request's grant, project, and category. A project is required before final approval.
The reservation is created in the same transaction as the final approval state and history event.
An expense remains approved but is not spending authority; purchase-order confirmation remains
blocked until the later procurement integration.

Each expense request has at most one reservation, identified by its database ID and unique
`expense_request_id`. The reservation stores its budget line, currency-bound amount, creating
approver, and server timestamp. A reservation starts `reserved`. A Funding Approver frees all or part of its open balance with a
non-blank reason ([NGO-30](ngo-30-reservation-release.md)). Releasing the whole balance is terminal and moves the expense to
`reservation_released`; a replacement expense request is required to reserve again. An active RFQ
must be cancelled before its reservation can be released. Reservation rows are retained and cannot
be edited or deleted through RPC.

## Atomicity and capacity

The final approval path resolves the approved line under a narrow server-side read, then calls the
existing `ngo.project.grant.allocation._lock()` protocol. This preserves the global funding lock
order and updates the grant and project revisions so a competing repeatable-read transaction must
retry with a fresh snapshot. Capacity is recomputed only after the lock. The batch amount for each
budget line must fit its available balance before any reservation row is created.

The reservation, request transition, and approval event share an Odoo savepoint and transaction.
The database uniqueness constraint and idempotent request lookup prevent retries from duplicating
a matching reservation. A mismatch or a released reservation is an explicit error.

Active reservations count as open exposure (their `open_amount`) in `ngo.budget.availability`;
released reservations do not, and a confirmed order's commitments replace the reservation's
exposure ([NGO-27](ngo-27-po-commitment-tracking.md)). Released requests are no longer eligible for procurement linking. Procurement linking and
reservation release share the allocation lock so release cannot race with a new RFQ link.
Aggregation is limited to budget-line IDs already selected by the caller's access-checked
availability query. The private approval calculation is limited to the exact approved line
selected for the authorized request and does not expose unrelated totals.

## Security and company boundary

Only the existing Grant Approver workflow may create a reservation. Direct create, write, and
delete calls are denied. Only Funding Approvers may release a reservation; the server checks
their role and allowed company. Request, budget line, grant, project, category, and company must
match, and both the allocation and budget line must be approved.

The internal capacity read uses a narrowly scoped elevation after the workflow has authorized the
final decision and selected one matching budget line. It does not expose source records or
cross-company totals to the approver.

## Upgrade and verification

The reservation model adds a new persistent table; no existing expense is backfilled or
automatically reserved. Existing requests keep their state and history. The addon version is
bumped. Uninstalling the expense addon removes the reservation table; a full rollback of a
persistent database still requires the matching database and filestore backup.

Tests cover final approval, project and budget-line eligibility, insufficient and batched capacity,
retry idempotency, release authorization and audit, source immutability, company isolation, and a
real PostgreSQL race using independent cursors. The race must commit one of two simultaneous
overspending approvals and reject the other after retry.
