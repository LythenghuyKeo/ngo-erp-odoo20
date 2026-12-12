# NGO-22: Expense Approval Workflow

## Status

Implementation contract for the NGO-22 expense approval workflow.

## Lifecycle and routing

Expense requests use these states:

| State | Meaning |
|---|---|
| `draft` | Requester may edit and submit the request |
| `pending_manager` | Waiting for an Expense Manager |
| `pending_grant_approver` | Waiting for a Grant Approver after manager approval |
| `approved_pending_reservation` | Both approval stages passed; spending is not authorized until NGO-26 reserves funding |
| `rejected` | Terminal rejection |

The requester submits their own draft. An Expense Manager may approve, reject, or return a
request at the manager stage. Approval routes it to a Grant Approver. A Grant Approver may approve,
reject, or return it at the final review stage. Approval at that stage ends in
`approved_pending_reservation`, not permission to spend.

The requester cannot decide their own request. The Grant Approver must also differ from the
Expense Manager who approved the first stage. Roles are group-based and existing company access rules remain in force; there is no per-user
approver assignment. Grant Approvers can read only requests awaiting their stage, completed
approval-pending-reservation requests, or rejected requests, not unrelated drafts or manager-stage
requests.

Reject and return decisions require a non-blank reason. Return takes the request back to an
editable Draft, preserving prior decisions so it can be amended and resubmitted. Reject is
terminal. Approval reasons are optional.

Drafts without approval history retain the existing manager deletion policy. A returned request
with retained decisions cannot be deleted; it must remain available for resubmission or audit.

While a request is in Draft, review, or approved-pending-reservation, its grant cannot be closed
or have its company, currency, or relevant period changed; its approved allocation cannot be
cancelled or returned. Rejection releases these guards.

## Decision history

Every submission and approval, rejection, or return creates an immutable
`ngo.expense.approval.event` linked to the expense request. The database-generated event ID and
parent request ID identify the history record. Events retain stage, outcome, actor, server time,
and reason. Events are ordered by their database ID. Request state and event creation are part of
the same Odoo transaction.

Requesters can read their own history. Expense Managers can read all history in their allowed
companies; Grant Approvers can read history for requests they can access. History cannot be
created, edited, or deleted through RPC;
only the server-side request workflow appends events.

## Reservation boundary

This workflow does not reserve funds, change budget availability, or authorize spending. NGO-26
must integrate an atomic reservation before `approved_pending_reservation` can become an effective
spending authorization. NGO-23 may link an approved-pending-reservation request to an unconfirmed
RFQ, but blocks PO confirmation until reservation integration is available
([NGO-23 contract](ngo-23-expense-procurement-link.md)).

## Upgrade and rollback

The module version increases to `20.0.1.1.0`. Odoo creates the new event table during module
upgrade. Existing expense requests remain in Draft and require no backfill. Before upgrading a
persistent database, back up the database and filestore together. Rolling back code does not erase
the event table or its history; restore the matching database and filestore backup for a full
rollback.
