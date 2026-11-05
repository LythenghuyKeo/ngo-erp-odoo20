# NGO-05 — Donor master data

Issue: NGO-05 *Implement Donor Master Data* (EPIC-01). Branch: feat/ngo-05-donor-master,
created from `main`. The dependency NGO-01 (Grant Master Enhancement) is not on `main` yet;
this change builds on the existing `ngo.grant` model.

## Decisions agreed before implementation

- Donor fields are maintained by **Grant Managers only**; Grant Viewers can read them.
- Donor status values are **Active / Inactive**.
- Potential duplicates match on **same name, email or tax ID** (case-insensitive) and are only
  flagged, never merged.

## Changes

- `addons/ngo_grants/models/res_partner.py` extends `res.partner` with `is_donor`,
  `donor_type`, `donor_status` (default Active) and a computed `donor_duplicate_ids`. All
  donor fields are readable only by Grant Viewer (implied by Grant Manager). Grant Manager is
  required (`AccessError` otherwise) to write a donor field, to create a contact whose stored
  donor values differ from the defaults, and to archive, rename or change the email or tax ID
  of a donor. The create check reads the stored record, so a `default_is_donor` context key
  cannot bypass it. Donor fields are `copy=False`. Inline child addresses (`child_ids`) get
  `default_is_donor=False`, so the Donors menu default does not make them donors, while a
  donor created with a parent company keeps the flag. `can_edit_donor` (Grant Manager plus
  Contacts Creation) makes the Donor tab read-only for everyone else. The duplicate list is
  computed with one query per batch, includes archived donors so they can be reactivated
  instead of re-created, and excludes the record and its organization during form edits too.
- `addons/ngo_grants/models/res_partner_merge.py` extends Odoo's contact merge wizard: merging
  a donor requires Grant Manager, and the surviving contact keeps the donor flag, type and
  status (the wizard skips `copy=False` fields), so moved grants still point at a donor.
- `addons/ngo_grants/domain/donor_rules.py` holds the pure rules: donor eligibility and a
  literal `=ilike` pattern (wildcards escaped) for duplicate matching.
- `addons/ngo_grants/models/grant.py` now raises `AccessError` (was `UserError`) when a
  non-manager activates or closes a grant; `AccessError` subclasses `UserError`, so existing
  callers still catch it. It also validates donor eligibility on create and when
  `donor_id` changes to a different partner (`ValidationError`). An unchanged donor is not
  re-checked, so grants keep donors that were later deactivated or archived. `donor_id` is
  declared `ondelete="restrict"` (Odoo's existing default for a required many2one, so the
  foreign key is unchanged) and its selection domain shows only active donors. The Grant
  Manager role check now lives in one helper, `is_grant_manager()`, used by both models.
- `addons/ngo_grants/views/donor_views.xml` adds a **Donor** tab and a duplicate warning to
  the contact form, a Donors list/search view, and the **NGO ERP → Donors** menu.
  `addons/ngo_grants/views/grant_views.xml` creates donor contacts from the grant's Donor field.
- `addons/ngo_grants/migrations/20.0.1.1.0/post-migrate.py` marks contacts already
  referenced by grants as donors, so existing donors stay selectable after the upgrade.
- Manifest version bumped to 20.0.1.1.0; `README.md` and `docs/architecture.md` updated.

## Access model

| Role | Read donor fields | Edit donor fields | Assign donor to grant |
|---|---|---|---|
| No grant group | No | No | No (no grant access) |
| Grant Viewer | Yes | No | No (read-only grants) |
| Grant Manager | Yes | Yes, with the Contacts **Creation** right | Active donors only |

In Odoo 20, internal users can only read contacts; creating or editing any contact needs
`base.group_partner_manager` (Contacts **Creation**). Grant Manager does **not** imply it,
because that would grant edit rights over every contact. Assign both to people who maintain
donors.

## Tests

`addons/ngo_grants/tests/test_donor.py` covers pure rules; manager maintenance; viewer and
non-grant-user rejection (including the context-default bypass); plain-contact creation and
copy by a non-grant user; valid, inactive, non-donor and archived donors on create;
reassignment to an inactive donor; historical grants after archiving; delete protection; and
duplicate flagging with literal wildcard matching (archived duplicates, batch computation and
form edits included); child addresses under the donor default and a donor created with a
company; `can_edit_donor` for viewers, managers without Contacts Creation and full managers;
non-managers archiving or renaming a donor; and merge carry-over and rejection. `addons/ngo_grants/tests/test_grant.py`
now uses a donor contact for its fixture.

## Migration and rollback

Upgrade with `make upgrade` (back up the database and filestore first). The post-migration
script is additive: it only sets `is_donor` on partners already used by grants. To roll back,
restore the backup. Downgrading code alone leaves unused donor columns on `res_partner`,
which is harmless.

## Out of scope

Donor payments, fundraising campaigns and donor portals (per the issue). Duplicates are merged,
when wanted, with Odoo's standard contact merge (extended as above).

## Known limitation

- Duplicate matching compares whole values case-insensitively in the database (`=ilike`), so a
  stored value with extra surrounding whitespace is matched only from the other side. The
  search is not index-assisted; store normalized match keys if the contact base grows very
  large.
- The tax ID match is scoped to donors and is separate from Odoo's own `same_vat_partner_id`
  warning, which compares against all contacts and handles EU prefixes. Both banners can
  appear for the same tax ID; this keeps the agreed donor-only name/email/tax ID criterion.
