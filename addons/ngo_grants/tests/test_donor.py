import psycopg2
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form
from odoo.tests.common import TransactionCase, new_test_user
from odoo.tools import mute_logger

from ..domain.donor_rules import check_donor_eligibility, duplicate_match_pattern
from ..models.grant import NgoGrant


class TestDonorRules(TransactionCase):
    def test_eligibility_when_active_donor_passes(self):
        check_donor_eligibility(True, "active", archived=False)

    def test_eligibility_when_not_donor_inactive_or_archived_raises(self):
        for args in ((False, "active", False), (True, "inactive", False), (True, "active", True)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                check_donor_eligibility(*args)

    def test_duplicate_pattern_when_wildcards_or_blank_escapes_or_skips(self):
        self.assertEqual(duplicate_match_pattern("  A_B%C\\ "), "A\\_B\\%C\\\\")
        self.assertIsNone(duplicate_match_pattern("   "))
        self.assertIsNone(duplicate_match_pattern(None))


class TestDonor(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Partner = cls.env["res.partner"]
        cls.donor = cls.Partner.create(
            {"name": "Global Health Fund", "is_donor": True, "donor_type": "foundation"}
        )
        contact_groups = "base.group_user,base.group_partner_manager"
        cls.approver = new_test_user(
            cls.env,
            login="test_donor_approver",
            groups="ngo_grants.group_grant_approver",
        )
        cls.manager = new_test_user(
            cls.env,
            login="donor_manager",
            groups=f"{contact_groups},ngo_grants.group_grant_manager",
        )
        cls.viewer = new_test_user(
            cls.env,
            login="donor_viewer",
            groups=f"{contact_groups},ngo_grants.group_grant_viewer",
        )
        cls.contact_user = new_test_user(cls.env, login="contact_user", groups=contact_groups)

    def _grant_vals(self, donor, **overrides):
        values = {
            "name": "Donor Grant",
            "donor_id": donor.id,
            "amount": 100.0,
            "agreement_reference": "DONOR-AWARD",
            "start_date": "2026-01-01",
            "end_date": "2026-12-31",
        }
        values.update(overrides)
        return values

    # Maintaining donor information

    def test_donor_when_manager_maintains_fields_succeeds(self):
        partners = self.Partner.with_user(self.manager)
        donor = partners.create({"name": "City Council", "is_donor": True})
        donor.write({"donor_type": "government", "donor_status": "inactive"})
        self.assertEqual(donor.donor_type, "government")
        self.assertEqual(donor.donor_status, "inactive")

    def test_donor_when_viewer_edits_fields_raises_access_error(self):
        donor = self.donor.with_user(self.viewer)
        self.assertEqual(donor.donor_type, "foundation")
        with self.assertRaises(AccessError):
            donor.write({"donor_status": "inactive"})
        with self.assertRaises(AccessError):
            self.Partner.with_user(self.viewer).create({"name": "Viewer Donor", "is_donor": True})
        donor.write({"phone": "+855 12 345 678"})
        self.assertEqual(donor.phone, "+855 12 345 678")

    def test_donor_when_user_outside_grant_groups_flags_contact_raises_access_error(self):
        partners = self.Partner.with_user(self.contact_user)
        with self.assertRaises(AccessError):
            partners.create({"name": "Sneaky Donor", "is_donor": True})
        with self.assertRaises(AccessError):
            partners.with_context(default_is_donor=True).create({"name": "Context Donor"})
        with self.assertRaises(AccessError):
            self.donor.with_user(self.contact_user).read(["donor_status"])

    def test_contact_when_user_outside_grant_groups_creates_plain_contact_succeeds(self):
        contact = self.Partner.with_user(self.contact_user).create({"name": "Plain Contact"})
        self.assertFalse(contact.sudo().is_donor)

    def test_donor_when_copied_is_not_a_donor(self):
        copy = self.donor.with_user(self.contact_user).copy()
        self.assertFalse(copy.sudo().is_donor)

    # Grant assignment

    def test_grant_when_donor_active_is_created(self):
        grant = self.env["ngo.grant"].with_user(self.manager).create(self._grant_vals(self.donor))
        self.assertEqual(grant.donor_id, self.donor)

    def test_grant_when_donor_inactive_rejects_assignment(self):
        self.donor.donor_status = "inactive"
        with self.assertRaises(ValidationError):
            self.env["ngo.grant"].with_user(self.manager).create(self._grant_vals(self.donor))

    def test_grant_when_partner_not_donor_rejects_assignment(self):
        partner = self.Partner.create({"name": "Not A Donor"})
        with self.assertRaises(ValidationError):
            self.env["ngo.grant"].with_user(self.manager).create(self._grant_vals(partner))

    def test_grant_when_donor_archived_rejects_assignment(self):
        self.donor.action_archive()
        with self.assertRaises(ValidationError):
            self.env["ngo.grant"].with_user(self.manager).create(self._grant_vals(self.donor))

    def test_grant_when_reassigned_to_inactive_donor_rejects_write(self):
        grant = self.env["ngo.grant"].with_user(self.manager).create(self._grant_vals(self.donor))
        inactive = self.Partner.create(
            {"name": "Paused Donor", "is_donor": True, "donor_status": "inactive"}
        )
        with self.assertRaises(ValidationError):
            grant.write({"donor_id": inactive.id})
        self.assertEqual(grant.donor_id, self.donor)

    def test_grant_when_donor_archived_or_inactivated_later_keeps_history(self):
        grant = self.env["ngo.grant"].with_user(self.manager).create(self._grant_vals(self.donor))
        self.donor.donor_status = "inactive"
        self.donor.action_archive()
        grant.invalidate_recordset()
        self.assertEqual(grant.donor_id, self.donor)
        grant.write({"name": "Renamed Grant", "donor_id": self.donor.id})
        grant.action_submit()
        grant.with_user(self.approver).action_approve()
        self.assertEqual(grant.state, "active")

    @mute_logger("odoo.sql_db")
    def test_donor_when_referenced_by_grant_cannot_be_deleted(self):
        self.env["ngo.grant"].create(self._grant_vals(self.donor))
        with self.assertRaises(psycopg2.errors.ForeignKeyViolation):
            self.donor.unlink()
            self.env.flush_all()

    # Duplicate flagging

    def test_duplicates_when_same_name_email_or_vat_are_flagged_not_merged(self):
        self.donor.write({"email": "grants@ghf.example", "vat": "KH-123"})
        same_name = self.Partner.create({"name": "global health fund", "is_donor": True})
        same_email = self.Partner.create(
            {"name": "GHF Office", "email": "GRANTS@ghf.example", "is_donor": True}
        )
        same_vat = self.Partner.create({"name": "GHF Asia", "vat": "kh-123", "is_donor": True})
        not_donor = self.Partner.create({"name": "Global Health Fund"})
        self.assertEqual(self.donor.donor_duplicate_ids, same_name | same_email | same_vat)
        self.assertEqual(same_email.donor_duplicate_ids, self.donor)
        self.assertFalse(not_donor.donor_duplicate_ids)
        self.assertEqual(len(self.Partner.search([("name", "=ilike", "global health fund")])), 3)

    def test_duplicates_when_values_differ_or_contain_wildcards_are_not_flagged(self):
        self.donor.write({"name": "Fund_A", "email": "a@fund.example"})
        other = self.Partner.create({"name": "FundXA", "email": "b@fund.example", "is_donor": True})
        self.assertFalse(self.donor.donor_duplicate_ids)
        self.assertFalse(other.donor_duplicate_ids)

    def test_duplicates_when_other_donor_archived_are_still_flagged(self):
        archived = self.Partner.create({"name": "Global Health Fund", "is_donor": True})
        archived.action_archive()
        self.assertEqual(self.donor.donor_duplicate_ids, archived)

    def test_duplicates_when_computed_in_batch_are_per_record(self):
        twin_a = self.Partner.create({"name": "Twin Fund", "is_donor": True})
        twin_b = self.Partner.create({"name": "TWIN FUND", "is_donor": True})
        partners = self.donor | twin_a | twin_b
        partners.invalidate_recordset(["donor_duplicate_ids"])
        self.assertEqual([p.donor_duplicate_ids for p in partners], [self.Partner, twin_b, twin_a])

    def test_duplicates_when_editing_in_form_exclude_the_record_itself(self):
        asia = self.Partner.create(
            {"name": "GHF Asia", "email": "asia@ghf.example", "is_donor": True}
        )
        with Form(self.donor.with_user(self.manager)) as form:
            form.email = "asia@ghf.example"
            self.assertEqual(len(form.donor_duplicate_ids), 1)
            self.assertEqual(form.donor_duplicate_ids[0], asia)

    # Form behavior

    def test_donor_when_children_created_with_donor_default_are_not_donors(self):
        partners = self.Partner.with_user(self.manager).with_context(default_is_donor=True)
        donor = partners.create(
            {"name": "Donor Org", "is_company": True, "child_ids": [(0, 0, {"name": "Office"})]}
        )
        self.assertTrue(donor.is_donor)
        self.assertFalse(donor.child_ids.is_donor)

    def test_donor_when_created_with_company_under_donor_default_stays_donor(self):
        org = self.Partner.create({"name": "Donor Org", "is_company": True})
        partners = self.Partner.with_user(self.manager).with_context(default_is_donor=True)
        person = partners.create({"name": "Jane Giver", "parent_id": org.id})
        self.assertTrue(person.is_donor)

    def test_can_edit_donor_when_user_lacks_manager_or_contact_rights_is_false(self):
        manager_without_contacts = new_test_user(
            self.env,
            login="manager_without_contacts",
            groups="base.group_user,ngo_grants.group_grant_manager",
        )
        self.assertFalse(self.donor.with_user(self.viewer).can_edit_donor)
        self.assertFalse(self.donor.with_user(manager_without_contacts).can_edit_donor)
        self.assertTrue(self.donor.with_user(self.manager).can_edit_donor)

    def test_donor_when_non_manager_archives_or_renames_raises_access_error(self):
        for user in (self.contact_user, self.viewer):
            donor = self.donor.with_user(user)
            for vals in ({"active": False}, {"name": "Renamed"}, {"email": "x@y.example"}):
                with self.subTest(user=user.login, vals=vals), self.assertRaises(AccessError):
                    donor.write(vals)
        contact = self.Partner.create({"name": "Plain Contact"})
        contact.with_user(self.contact_user).write({"name": "Renamed Contact", "active": False})
        self.assertFalse(contact.active)
        self.donor.with_user(self.manager).action_archive()
        self.assertFalse(self.donor.active)

    # Merging contacts

    def _merge(self, user, partners, dst_partner):
        wizard = self.env["base.partner.merge.automatic.wizard"].with_user(user)
        wizard._merge(partners.ids, dst_partner=dst_partner, extra_checks=False)

    def test_merge_when_donor_merged_into_contact_keeps_donor_and_grants(self):
        grant = self.env["ngo.grant"].create(self._grant_vals(self.donor))
        contact = self.Partner.create({"name": "Global Health Fund Ltd"})
        self._merge(self.manager, self.donor | contact, contact)
        self.assertFalse(self.donor.exists())
        self.assertEqual(grant.donor_id, contact)
        self.assertTrue(contact.is_donor)
        self.assertEqual(contact.donor_type, "foundation")
        self.assertEqual(contact.donor_status, "active")

    def test_merge_when_user_is_not_grant_manager_rejects_donor_merge(self):
        contact = self.Partner.create({"name": "Other Contact"})
        with self.assertRaises(AccessError):
            self._merge(self.viewer, self.donor | contact, contact)
        self.assertTrue(self.donor.exists())

    def test_merge_when_source_has_reviewed_grant_rejects_without_moving_donor(self):
        contact = self.Partner.create({"name": "Merge Destination"})
        grant = self.env["ngo.grant"].with_user(self.manager).create(self._grant_vals(self.donor))
        grant.action_submit()
        for state in ("submitted", "active", "closed"):
            if state == "active":
                grant.with_user(self.approver).action_approve()
            elif state == "closed":
                grant.action_close()
            with self.subTest(state=state), self.assertRaises(UserError):
                self._merge(self.manager, self.donor | contact, contact)
            self.assertTrue(self.donor.exists())
            self.assertEqual(grant.donor_id, self.donor)
            self.assertEqual(grant.state, state)

    def test_merge_when_source_donor_flag_removed_still_protects_reviewed_grant(self):
        contact = self.Partner.create({"name": "Merge Destination"})
        grant = self.env["ngo.grant"].with_user(self.manager).create(self._grant_vals(self.donor))
        grant.action_submit()
        self.donor.with_user(self.manager).write({"is_donor": False})
        with self.assertRaises(UserError):
            self._merge(self.contact_user, self.donor | contact, contact)
        self.assertEqual(grant.donor_id, self.donor)

    def test_merge_when_legacy_source_grant_keeps_baseline_editability(self):
        contact = self.Partner.create({"name": "Legacy Merge Destination"})
        grant = self.env["ngo.grant"].with_user(self.manager).create(self._grant_vals(self.donor))
        super(NgoGrant, grant).write({"state": "active", "legacy_approval": True})
        self._merge(self.manager, self.donor | contact, contact)
        self.assertEqual(grant.donor_id, contact)
        self.assertTrue(grant.legacy_approval)

    def test_merge_when_reviewed_donor_is_destination_keeps_approved_identity(self):
        contact = self.Partner.create({"name": "Merge Source"})
        grant = self.env["ngo.grant"].with_user(self.manager).create(self._grant_vals(self.donor))
        grant.action_submit()
        grant.with_user(self.approver).action_approve()
        self._merge(self.manager, self.donor | contact, self.donor)
        self.assertEqual(grant.donor_id, self.donor)
        self.assertEqual(grant.approved_by, self.approver)
