from datetime import date
from unittest import TestCase
from unittest.mock import patch

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form
from odoo.tests.common import TransactionCase, new_test_user

from ..domain.grant_rules import validate_agreement, validate_grant


class TestGrantAgreementRules(TransactionCase):
    def test_agreement_when_reference_or_dates_missing_rejects_activation(self):
        today = date(2026, 1, 1)
        for values in (
            (None, today, today),
            ("  ", today, today),
            ("A-1", None, today),
            ("A-1", today, None),
        ):
            with self.subTest(values=values), self.assertRaises(ValueError):
                validate_agreement(*values)
        validate_agreement("A-1", today, today)

    def test_amount_when_nonpositive_or_nonfinite_rejects_award(self):
        for amount in (0, -1, float("nan"), float("inf"), float("-inf")):
            with self.subTest(amount=amount), self.assertRaises(ValueError):
                validate_grant(amount, None, None)
        validate_grant(0.01, None, None)


class TestGrantAgreement(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.grants = cls.env["ngo.grant"]
        cls.attachments = cls.env["ir.attachment"]
        cls.donor = cls.env["res.partner"].create({"name": "Agreement Donor", "is_donor": True})
        cls.approver = new_test_user(
            cls.env,
            login="test_grant_agreement_approver",
            groups="ngo_grants.group_grant_approver",
        )
        cls.manager = new_test_user(
            cls.env,
            login="agreement_manager",
            groups="base.group_user,ngo_grants.group_grant_manager",
        )
        cls.viewer = new_test_user(
            cls.env,
            login="agreement_viewer",
            groups="base.group_user,ngo_grants.group_grant_viewer",
        )
        cls.no_role = new_test_user(cls.env, login="agreement_no_role", groups="base.group_user")

    def _values(self, **overrides):
        values = {
            "name": "Agreement Grant",
            "donor_id": self.donor.id,
            "amount": 100,
            "agreement_reference": "AWARD-001",
            "start_date": "2026-01-01",
            "end_date": "2026-12-31",
            "reporting_frequency": "quarterly",
            "funding_terms": "Restricted to the agreed activities.",
        }
        values.update(overrides)
        return values

    def _create_grant(self, **overrides):
        return self.grants.with_user(self.manager).create(self._values(**overrides))

    def _document_values(self, grant, **overrides):
        values = {
            "name": "Agreement.txt",
            "res_model": "ngo.grant",
            "res_id": grant.id,
            "type": "binary",
            "raw": b"Signed award terms",
            "public": False,
        }
        values.update(overrides)
        return values

    def _document_bytes(self, document):
        with document.raw.open() as content:
            return content.read()

    def test_agreement_when_manager_creates_edits_and_reads_persists_terms(self):
        grant = self._create_grant(agreement_reference="  AWARD-001  ")
        self.assertEqual(grant.agreement_reference, "AWARD-001")
        grant.write(
            {
                "funding_terms": "Updated terms",
                "reporting_frequency": "annual",
                "agreement_reference": "  AWARD-002  ",
            }
        )
        grant.invalidate_recordset()
        self.assertEqual(
            (grant.agreement_reference, grant.funding_terms, grant.reporting_frequency),
            ("AWARD-002", "Updated terms", "annual"),
        )
        viewer_data = grant.with_user(self.viewer).read(
            ["agreement_reference", "funding_terms", "reporting_frequency"]
        )[0]
        self.assertEqual(viewer_data["agreement_reference"], "AWARD-002")

    def test_agreement_when_draft_incomplete_remains_editable(self):
        grant = self._create_grant(
            agreement_reference=False, start_date=False, end_date=False, reporting_frequency=False
        )
        grant.write({"name": "Incomplete Draft"})
        self.assertEqual(grant.state, "draft")
        self.assertFalse(grant.agreement_reference)

    def test_agreement_when_activation_complete_including_same_day_succeeds(self):
        grant = self._create_grant(start_date="2026-01-01", end_date="2026-01-01")
        grant.action_submit()
        grant.with_user(self.approver).action_approve()
        self.assertEqual(grant.state, "active")
        grant.action_close()
        self.assertEqual(grant.state, "closed")

    def test_agreement_when_submission_incomplete_rejects_without_transition(self):
        for missing in ({"agreement_reference": "  "}, {"start_date": False}, {"end_date": False}):
            grant = self._create_grant(**missing)
            with self.subTest(missing=missing), self.assertRaises(ValidationError):
                grant.action_submit()
            self.assertEqual(grant.state, "draft")

    def test_agreement_when_created_active_rejects_direct_bypass(self):
        for missing in (
            {},
            {"agreement_reference": False},
            {"start_date": False},
            {"end_date": False},
        ):
            with self.subTest(missing=missing), self.assertRaises(UserError):
                self._create_grant(state="active", **missing)

    def test_agreement_when_amount_invalid_rejects_create_and_write(self):
        grant = self._create_grant()
        for amount in (0, -1):
            with self.subTest(amount=amount), self.assertRaises(ValidationError):
                self._create_grant(amount=amount)
            with self.subTest(amount=amount), self.assertRaises(ValidationError):
                grant.write({"amount": amount})
            self.assertEqual(grant.amount, 100)

    def test_agreement_when_end_before_start_rejects_create_and_write(self):
        with self.assertRaises(ValidationError):
            self._create_grant(end_date="2025-12-31")
        grant = self._create_grant()
        with self.assertRaises(ValidationError):
            grant.write({"end_date": "2025-12-31"})
        self.assertEqual(grant.end_date, date(2026, 12, 31))

    def test_agreement_when_viewer_or_no_role_edits_denies_without_changes(self):
        grant = self._create_grant()
        for user in (self.viewer, self.no_role):
            for values in (
                {"agreement_reference": "FORBIDDEN"},
                {"funding_terms": "FORBIDDEN"},
                {"reporting_frequency": "annual"},
            ):
                with self.subTest(user=user.login, values=values):
                    with TestCase.assertRaises(self, AccessError):
                        grant.with_user(user).write(values)
                    grant.invalidate_recordset()
                    self.assertEqual(grant.agreement_reference, "AWARD-001")
                    self.assertEqual(grant.funding_terms, "Restricted to the agreed activities.")
                    self.assertEqual(grant.reporting_frequency, "quarterly")

    def test_documents_when_manager_uploads_replaces_and_removes_follow_grant_access(self):
        grant = self._create_grant()
        document = self.attachments.with_user(self.manager).create(self._document_values(grant))
        self.assertEqual(
            self._document_bytes(document.with_user(self.viewer)), b"Signed award terms"
        )
        document.write({"raw": b"Corrected scan", "name": "Corrected.txt"})
        document.invalidate_recordset()
        self.assertEqual(self._document_bytes(document.with_user(self.viewer)), b"Corrected scan")
        self.assertEqual((document.res_model, document.res_id), ("ngo.grant", grant.id))
        document.unlink()
        self.assertFalse(document.exists())

    def test_documents_when_viewer_or_no_role_mutates_denies_without_changes(self):
        grant = self._create_grant()
        document = self.attachments.with_user(self.manager).create(self._document_values(grant))
        for user in (self.viewer, self.no_role):
            operations = (
                lambda: self.attachments.with_user(user).create(self._document_values(grant)),
                lambda: document.with_user(user).write({"raw": b"FORBIDDEN"}),
                document.with_user(user).unlink,
                lambda: document.with_user(user).write({"res_id": 0}),
            )
            for operation in operations:
                with self.subTest(user=user.login), TestCase.assertRaises(self, AccessError):
                    operation()
                document.invalidate_recordset()
                self.assertTrue(document.exists())
                self.assertEqual(self._document_bytes(document), b"Signed award terms")
                self.assertEqual(document.res_id, grant.id)
                self.assertEqual(
                    self.attachments.search_count(
                        [("res_model", "=", "ngo.grant"), ("res_id", "=", grant.id)]
                    ),
                    1,
                )

    def test_documents_when_no_role_reads_or_downloads_denies_access(self):
        grant = self._create_grant()
        document = self.attachments.with_user(self.manager).create(self._document_values(grant))
        with self.assertRaises(AccessError):
            document.with_user(self.no_role).read(["name", "raw"])
        with self.assertRaises(AccessError):
            self.env["ir.binary"].with_user(self.no_role)._find_record(
                res_model="ir.attachment", res_id=document.id, field="raw"
            )
        downloaded = (
            self.env["ir.binary"]
            .with_user(self.viewer)
            ._find_record(res_model="ir.attachment", res_id=document.id, field="raw")
        )
        self.assertEqual(self._document_bytes(downloaded), b"Signed award terms")

    def test_documents_when_made_public_token_shared_empty_or_unlinked_rejects(self):
        grant = self._create_grant()
        for values in (
            {"public": True},
            {"access_token": "test-document-token"},
            {"raw": b""},
            {"res_id": 0},
            {"type": "url", "url": "https://example.org"},
        ):
            with self.subTest(values=values), self.assertRaises(ValidationError):
                self.attachments.with_user(self.manager).create(
                    self._document_values(grant, **values)
                )
        document = self.attachments.with_user(self.manager).create(self._document_values(grant))
        for values in ({"public": True}, {"access_token": "test-document-token"}, {"raw": b""}):
            with self.subTest(values=values), self.assertRaises(ValidationError):
                document.write(values)
        self.assertFalse(document.public)
        self.assertFalse(document.access_token)
        self.assertEqual(self._document_bytes(document), b"Signed award terms")

    def test_documents_when_reparented_rejects_and_keeps_original_link(self):
        grant = self._create_grant()
        other = self._create_grant()
        document = self.attachments.with_user(self.manager).create(self._document_values(grant))
        for values in (
            {"res_id": other.id},
            {"res_model": "res.partner", "res_id": self.donor.id},
            {"res_model": False, "res_id": 0},
        ):
            with self.subTest(values=values), self.assertRaises(ValidationError):
                document.write(values)
            self.assertEqual((document.res_model, document.res_id), ("ngo.grant", grant.id))

    def test_documents_when_database_content_written_directly_validates_bytes_and_metadata(self):
        grant = self._create_grant()
        with patch.object(type(self.attachments), "_storage", return_value="db"):
            document = self.attachments.with_user(self.manager).create(self._document_values(grant))
            self.assertFalse(document.store_fname)
            original_checksum = document.checksum
            with self.assertRaises(ValidationError):
                document.write({"db_datas": b""})
            self.assertEqual(self._document_bytes(document), b"Signed award terms")
            with self.assertRaises(ValidationError):
                document.write({"db_datas": b"Bypassed metadata"})
            document.write({"raw": b"Replaced database file"})
            document.invalidate_recordset()
            self.assertEqual(self._document_bytes(document), b"Replaced database file")
            self.assertEqual(document.file_size, len(b"Replaced database file"))
            self.assertNotEqual(document.checksum, original_checksum)
            other = self.attachments.with_user(self.manager).create(
                {"name": "Unlinked.txt", "raw": b"Original unlinked file"}
            )
            with self.assertRaises(ValidationError):
                other.write({"res_model": "ngo.grant", "res_id": grant.id, "db_datas": b""})
            other.invalidate_recordset()
            self.assertFalse(other.res_model)
            self.assertFalse(other.res_id)
            self.assertEqual(self._document_bytes(other), b"Original unlinked file")

    def test_documents_when_action_called_scopes_views_and_checks_access(self):
        grant = self._create_grant()
        other = self._create_grant()
        document = self.attachments.with_user(self.manager).create(self._document_values(grant))
        self.attachments.with_user(self.manager).create(self._document_values(other))
        for user, suffix in ((self.manager, ""), (self.viewer, "_readonly")):
            action = grant.with_user(user).action_view_agreement_documents()
            self.assertEqual(self.attachments.with_user(user).search(action["domain"]), document)
            self.assertEqual(action["context"]["default_res_id"], grant.id)
            self.assertEqual(
                action["views"][1][0],
                self.env.ref(f"ngo_grants.view_agreement_document_form{suffix}").id,
            )
            grant.invalidate_recordset(["agreement_document_count"])
            self.assertEqual(grant.with_user(user).agreement_document_count, 1)
        with self.assertRaises(AccessError):
            grant.with_user(self.no_role).action_view_agreement_documents()

    def test_documents_when_unrelated_public_attachment_read_preserves_native_behavior(self):
        attachment = self.attachments.create(
            {"name": "Public.txt", "raw": b"Public", "public": True}
        )
        self.assertEqual(self._document_bytes(attachment.with_user(self.no_role)), b"Public")
        downloaded = (
            self.env["ir.binary"]
            .with_user(self.no_role)
            ._find_record(res_model="ir.attachment", res_id=attachment.id, field="raw")
        )
        self.assertEqual(self._document_bytes(downloaded), b"Public")

    def test_agreement_when_using_grant_and_document_forms_persists_binary(self):
        grant = self._create_grant()
        with Form(grant, view="ngo_grants.view_ngo_grant_form") as form:
            form.agreement_reference = "FORM-AWARD"
            form.reporting_frequency = "monthly"
        self.assertEqual(grant.agreement_reference, "FORM-AWARD")
        action = grant.action_view_agreement_documents()
        model = self.attachments.with_user(self.manager).with_context(**action["context"])
        with Form(model, view="ngo_grants.view_agreement_document_form") as form:
            form.name = "Form upload.txt"
            form.raw = b"Form award document"
        document = form.record
        self.assertEqual((document.res_model, document.res_id), ("ngo.grant", grant.id))
        self.assertEqual(
            self._document_bytes(document.with_user(self.viewer)), b"Form award document"
        )
