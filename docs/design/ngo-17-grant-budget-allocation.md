# NGO-17 — Grant budget allocation approval

Baseline: NGO-13 branch commit 957a372. The requester approved this workflow on
2026-11-22. Extend the existing allocation/category line, not a new budget header.
Category ownership remains in NGO Projects for compatibility with this baseline;
this deliberately differs from the earlier NGO-12 proposed owner.

## Policy

Assigned NGO Project Managers prepare never-approved Draft lines. Funding Approvers
alone approve, return, cancel, close, reopen, review legacy lines, and amend returned
previously approved lines. Self-approval requires both roles. Category maintenance
remains under Grant Manager; budget users receive company-scoped category read only.

Transitions: Draft → Approved; Draft/Approved → Cancelled; Approved/Cancelled → Draft;
Approved → Closed; Closed → Approved. Every decision except ordinary approval needs
a nonblank reason. Closed retains its approved ceiling. Cancel or return releases
category authority. Closed lines must reopen before return/cancellation.

Draft amount is finite and nonnegative; approval needs a positive amount at currency
precision. New selections require an active category. Archived categories preserve
historical amounts but cannot receive a fresh approval. Allocation and category
identity cannot change. Only never-decided drafts may be deleted; copies are rejected.

Approved and Closed category totals (including legacy-held lines) cannot exceed the
allocation. The allocation must be Approved before category authorization, its grant
Active and project unarchived. Company and currency must match the allocation and
company. Allocation decisions cannot return/cancel a parent with retained authorized
children; reductions cannot undercut them. Grant/project limits remain enforced by
the existing allocation policy. Totals are ceilings, not cash, expense availability,
or accounting balances. No reservation, FX or accounting integration is introduced.

Reuse the grant → project → allocation lock/revision protocol; category selection
locks follow allocations, in ID order. All financial changes are atomic, including
batches and audit snapshots. Complete sibling validation uses narrow private sudo
reads returning only generic errors. Displayed totals use normal authorized access.

## Authorization and mutation paths

Global company and allocation-parent access restrictions apply to budget lines and
events. Grant-only roles gain no budget authority. Protect state, derived fields,
legacy flags and audit fields in create/write/defaults/relational operations. Every
public decision checks Funding Approver and record access. No context bypass exists.
Events store immutable old/new state, amount, currency, category, actor, time and
reason; financial decisions are not posted to native chatter.

## Upgrade and recovery

Bump NGO Projects to 20.0.1.2.0. Pre-migration refuses duplicate allocation/category
pairs before adding database uniqueness, reporting IDs only. It also refuses invalid
amounts or mismatched company/category data rather than silently rewriting records.
Existing Approved/Closed rows retain their state, IDs and amounts but acquire a
legacy review hold and count against capacity. They carry no invented approval actor
or time. A Funding Approver review validates current eligibility/capacity and records
a real review event before clearing the hold. A reasoned legacy return withdraws
unverified authority to Draft for remediation while preserving the original snapshot.
Over-capacity legacy data blocks new authorization until corrected through returns.

New fields have no historical approval defaults. Draft rows remain drafts. Fresh
install and upgrade tests run only in disposable ngo_test databases. Production
upgrade needs matched database/filestore backup and explicit authorization. Recovery
restores the matched pre-upgrade database/filestore and previous application version;
manual table deletion is not rollback.

## Verification

Test exact ceiling and one currency increment over, cofunding and hidden siblings,
all transitions and retained states, parent guards, real-user roles, cross-company
access, defaults/direct writes, archive history, duplicate identities, batch rollback,
legacy review and migration preflight. Run make quality, fresh make test and make
test-update, make devlog, make docs-check and git diff --check. Runtime Odoo APIs must
be verified from the running pinned container source before implementation.

Design review passed before implementation. Legacy-held Closed may withdraw directly
to Draft; verified Closed must reopen first. Close/reopen preserve existing authority
and therefore allow archived historical categories. Only fresh approval/review needs
an active category. Existing expense requests remain budget-neutral; their baseline
regression suite runs alongside this change.
