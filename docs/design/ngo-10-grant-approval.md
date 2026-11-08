# NGO-10: Grant approval lifecycle

Requester decisions (2026-11-08): use a separate Grant Approver role; self-approval
is allowed. Preserve existing active/closed grants with explicit legacy provenance
and no invented historical actor/time. Implement on main including NGO-09.

## Transitions and authorization

| Source | Operation | Target | Role |
|---|---|---|---|
| draft | submit | submitted | Grant Manager |
| submitted | approve | active | Grant Approver |
| submitted | return | draft | Grant Approver |
| active | close | closed | Grant Manager |

All other transitions fail. Keep `action_activate` as a compatibility alias for
approval: it requires the approver role and a submitted grant. It cannot activate
a draft. Approvers imply managers to reuse grant/document edit rights; assigning
Manager alone grants no approval authority. No users receive Approver automatically.

Create always starts in draft, including context defaults and copies. Reject client
state changes and supplied audit/legacy fields on create/write, without any context
bypass. Explicit create values also reset all audit/provenance defaults, including
client-supplied context defaults. Private transition methods call the next ORM write implementation after
role/access checks, validation of the entire batch, and agreement validation.
No raw SQL or manual commits in grant methods. The contact merge adapter uses a
narrow sudo read only to apply the same term-freeze guard before native FK
reassignment; this also covers contacts whose donor flag was cleared, and returns
no privileged data. A reviewed destination donor remains unchanged and is allowed. Each transition and financial edit updates the same grant row. Under Odoo's
repeatable-read isolation a stale concurrent update must cause a serialization
failure and whole-request retry. No separate locking SQL is needed. Concurrency
behavior remains unverified until tested against the actual runtime.

Submit and approve validate NGO-09 reference and dates. Reviewed business fields
(donor, amount, currency, dates, agreement reference, terms and reporting frequency)
are editable in draft only for new grants. Return enables amendments and resubmission.
Existing legacy active/closed rows retain baseline editability because their
historical agreement data can be incomplete. Name changes remain allowed.

## Audit and migration

Store read-only, non-copying submitted/approved/returned/closed actor and datetime
pairs. Retain the most recent actor/time for each operation across return/resubmit;
this is a latest-operation audit, not a complete immutable event history. A new
persistent audit model and chatter are outside this focused change.

Module version 20.0.1.3.0 adds nullable audit fields and `legacy_approval` (false for
new grants). A versioned post-migration uses the ORM's parent write implementation
solely to mark active/closed rows without approval actor/time, preserving new approvals
even if rerun later. Do not relabel legacy draft rows, rewrite
states, assign companies or fabricate approvers/times. Run migration twice in tests
to prove repeatability. Legacy active grants can close; legacy closed grants stay
closed. Copies start draft with cleared audit/provenance.

No company field or grant record rules exist on current main. This change preserves
that limitation; company mapping/isolation needs the separately reviewed NGO-07
implementation. There are no expenditure models to integrate here: active is the
eligibility state for later spending controls; draft/submitted/closed cannot authorize
spending. Expense approvals are excluded.

## Validation and rollback

Test the pure matrix exhaustively and test ORM actions, denied roles, direct writes,
context defaults, copies, batch atomicity, agreement checks and legacy migration
with real non-admin users. Run fresh install and upgrade only in disposable test
databases, plus quality/docs checks. Rehearse baseline seed → module upgrade → verify
to validate actual migration discovery. No persistent database upgrade is authorized.

Before any later authorized persistent upgrade, back up database and filestore
together. Rollback restores that pair with the compatible previous code. A code-only
revert cannot handle submitted rows or undo migrated provenance safely.

## Upgrade rehearsal (not yet executed)

Use two copies of the addon: main at 6b87daa8432f72598c40e78d76d02b2657b92f95
for seed, then this change for upgrade/verify. Keep the same disposable database
and filestore for all phases. Set TEST_DB to ngo_test_ngo10_upgrade.

1. Run `make test TEST_DB=ngo_test_ngo10_upgrade` with the baseline addon.
2. Pipe `scripts/check_grant_approval_upgrade.py` into baseline `odoo shell`
   with NGO_APPROVAL_UPGRADE_PHASE=seed, database ngo_test_ngo10_upgrade,
   --no-http and --stop-after-init. The script commits only disposable fixtures.
3. Switch the addon mount/image to this version and run
   `make test-update TEST_DB=ngo_test_ngo10_upgrade`.
4. Pipe the same script into updated `odoo shell` with
   NGO_APPROVAL_UPGRADE_PHASE=verify and the same database. Verification rolls back.
5. Separately run a fresh install in ngo_test_ngo10_fresh. No database drop is needed.

The automated ORM migration test invokes the actual post-migration function twice,
including a genuinely approved new grant, but does not prove migration discovery
or a real pre-upgrade schema. The baseline-to-upgrade rehearsal is required for that.
