# NGO-10: Grant approval lifecycle

Requester decisions (2026-11-08): add a separate Grant Approver role and allow
self-approval. Keep existing active and closed grants with explicit legacy provenance and
no invented actor or time. Build on main, including NGO-09.

## Transitions and authorization

| Source | Operation | Target | Role |
|---|---|---|---|
| draft | submit | submitted | Grant Manager |
| submitted | approve | active | Grant Approver |
| submitted | return | draft | Grant Approver |
| active | close | closed | Grant Manager |

All other transitions fail. `action_activate` stays as an alias for approval. It needs the
approver role and a submitted grant, and cannot activate a draft. Approvers imply managers,
so they reuse grant and document edit rights. Manager alone gives no approval authority.
No user gets Approver automatically.

Rules for create and write:

- Create always starts in draft, including context defaults and copies.
- Client state changes and client-supplied audit or legacy fields are rejected on create
  and write. No context key bypasses this. Explicit create values also reset all audit and
  provenance defaults, including defaults from context.
- Private transition methods call the next ORM write only after role and access checks,
  validation of the whole batch, and agreement validation.
- No raw SQL and no manual commits in grant methods.
- The contact merge adapter uses a narrow `sudo` read to apply the same term-freeze guard
  before native FK reassignment. It also covers contacts whose donor flag was cleared and
  returns no privileged data. A reviewed destination donor stays unchanged and is allowed.

Every transition and financial edit updates the same grant row. Under Odoo's
repeatable-read isolation, a stale concurrent update must fail with a serialization error
and retry the whole request. No separate locking SQL is needed. This is unverified until
tested on the real runtime.

Submit and approve validate the NGO-09 agreement reference and dates. The reviewed business
fields are donor, amount, currency, dates, agreement reference, terms and reporting
frequency. For new grants they are editable in draft only. Return reopens them for
amendment and resubmission. Legacy active and closed rows keep baseline editability
because their agreement data may be incomplete. Name changes stay allowed.

## Audit and migration

Store read-only, non-copying actor and datetime pairs for submitted, approved, returned
and closed. Each pair keeps the latest actor and time for that operation across
return and resubmit. This is not a full immutable history. A new audit model and chatter
are out of scope.

Module version 20.0.1.3.0 adds nullable audit fields and `legacy_approval` (false for new
grants). A versioned post-migration marks active and closed rows that have no approval
actor or time, using the ORM's parent write. It keeps new approvals even if rerun. It does
not relabel legacy draft rows, rewrite states, assign companies or invent approvers or
times. Tests run it twice to prove repeatability. Legacy active grants can close. Legacy
closed grants stay closed. Copies start in draft with audit and provenance cleared.

There is no company field or grant record rule on main. This change keeps that limit.
Company mapping and isolation belong to the NGO-07 implementation. No expenditure models
exist yet. Active is the state that later spending controls will require. Draft, submitted
and closed cannot authorize spending. Expense approvals are out of scope.

## Validation and rollback

Test the pure transition matrix fully. Test ORM actions, denied roles, direct writes,
context defaults, copies, batch atomicity, agreement checks and legacy migration with real
non-admin users. Run fresh install and upgrade only in disposable test databases, plus
quality and docs checks. No persistent database upgrade is authorized.

Before any later authorized persistent upgrade, back up database and filestore together.
Rollback restores that pair with the matching older code. A code-only revert cannot handle
submitted rows or undo the migrated provenance.

## Upgrade rehearsal (not yet run)

The automated migration test calls the post-migration function twice, including a newly
approved grant. It does not prove migration discovery or a real pre-upgrade schema, so the
rehearsal below is required. Use two copies of the addon: main at
`6b87daa8432f72598c40e78d76d02b2657b92f95` for the seed, then this change for upgrade and
verify. Keep the same disposable database and filestore throughout.

1. Run `make test TEST_DB=ngo_test_ngo10_upgrade` with the baseline addon.
2. Switch the addon mount or image to this version and run
   `make test-update TEST_DB=ngo_test_ngo10_upgrade`.
3. Run a fresh install in `ngo_test_ngo10_fresh`. No database drop is needed.
