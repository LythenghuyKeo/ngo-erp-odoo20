# NGO-23: Approved Expense to Purchase Order Link

## Status

Implementation contract for linking approved expense requests to existing Odoo RFQs.

## Scope and source references

NGO-23 links an existing `purchase.order` to one `ngo.expense.request`. It does not create
purchase orders, purchase lines, or NGO funding commitments. The purchase order retains its
expense request reference after cancellation; copying a purchase order does not copy the link.

An expense request stores the vendor before submission. A vendor is required to submit a new
request and cannot be changed after submission. Existing requests without a vendor remain
unchanged, but cannot be linked to procurement.

The expense request is the source of truth for grant and project. A purchase order must match the
request's company and vendor. Vendor contacts are aligned by their commercial partner. If NGO
funding commitments already exist for the purchase order, each must match the request's grant and
project; a commitment's explicit expense request, when present, must match as well. This link does
not create or update commitments.

## Eligibility and lifecycle

Only a request in `approved_pending_reservation` with an active reservation can be linked. The
link is permitted only while the purchase order is an unconfirmed RFQ (`draft`, `sent`, or
`to approve`). An active RFQ must be cancelled before the reservation can be released. After
release, the request moves to `reservation_released` and cannot be linked to a replacement RFQ.

A request may have one active purchase order. Cancelled purchase orders retain their source
reference and no longer count as active, so a replacement RFQ can be linked. A stored, unique
active-request key enforces this rule in PostgreSQL as well as in the ORM.

Linking an RFQ does not authorize spending. Every purchase order linked to an expense request is
blocked from confirmation until NGO-26 adds and verifies reservation authorization. Both native
confirmation actions and direct ORM state writes must respect this boundary.

## Authorization and company boundary

Only Odoo Purchase Users may link a request. They may read only expense requests in
`approved_pending_reservation` and in their allowed companies. The server validates request state,
active reservation, vendor, company, existing funding references, and active-link uniqueness;
view domains are only an aid to selection.

The purchase order's source reference cannot be changed or cleared after assignment. Company
consistency is enforced on the relation and revalidated when the linked order's vendor or company
changes.

## Upgrade and rollback

The `ngo_procurement` module version increases to `20.0.1.4.0`. The upgrade adds nullable vendor
and purchase-order link columns; existing records require no backfill. Existing expense requests
without a vendor cannot be submitted until a vendor is selected, and pending or completed requests
are not rewritten.

Before upgrading a persistent database, back up the database and filestore together. Reverting
code does not remove the added columns or links; restore the matching database and filestore
backup for a full rollback.
