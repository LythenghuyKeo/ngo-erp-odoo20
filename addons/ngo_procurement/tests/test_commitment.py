from .common import ProcurementCase


class TestFundingCommitment(ProcurementCase):
    def test_commitment_model_has_expected_fields(self):
        Commitment = self.env["ngo.funding.commitment"]

        expected_fields = {
            "purchase_line_id",
            "expense_request_id",
            "budget_line_id",
            "grant_id",
            "allocation_id",
            "company_id",
            "currency_id",
            "committed_amount",
            "billed_amount",
            "released_amount",
            "open_amount",
            "overbilled_amount",
            "state",
        }

        self.assertTrue(expected_fields.issubset(Commitment._fields))

    def test_purchase_line_has_database_unique_constraint(self):
        """Uniqueness must hold under concurrent transactions."""
        self.env.cr.execute(
            """
            SELECT COUNT(*)
              FROM pg_constraint
             WHERE conrelid = 'ngo_funding_commitment'::regclass
               AND contype = 'u'
               AND pg_get_constraintdef(oid) LIKE '%purchase_line_id%'
            """
        )
        self.assertEqual(self.env.cr.fetchone()[0], 1)

    def test_commitment_rejects_company_mismatch(self):
        """A PO must not use a budget line from another company."""
        from odoo.exceptions import ValidationError

        company_a = self.env.company
        company_b = self.env["res.company"].create(
            {
                "name": "Procurement Company B",
                "currency_id": company_a.currency_id.id,
            }
        )

        budget_line = self._funding_budget_line(company_b, code="PROC-B")

        vendor = self.env["res.partner"].create(
            {
                "name": "Procurement Test Vendor",
            }
        )

        purchase = self.env["purchase.order"].create(
            {
                "partner_id": vendor.id,
                "company_id": company_a.id,
            }
        )

        purchase_line = self.env["purchase.order.line"].create(
            {
                "order_id": purchase.id,
                "name": "Test Procurement",
                "product_id": self.env["product.product"]
                .create(
                    {
                        "name": "Procurement Test Product",
                        "purchase_ok": True,
                    }
                )
                .id,
                "date_planned": "2026-11-25 09:00:00",
                "product_qty": 1,
                "uom_id": self.env.ref("uom.product_uom_unit").id,
                "price_unit": 100,
            }
        )

        with self.assertRaises(ValidationError):
            self.env["ngo.funding.commitment"].create(
                {
                    "purchase_line_id": purchase_line.id,
                    "budget_line_id": budget_line.id,
                }
            )

    def test_commitment_accepts_same_company(self):
        """A PO line and budget line from the same company are valid."""
        company = self.env.company
        budget_line = self._funding_budget_line(company, code="PROC_OK")

        vendor = self.env["res.partner"].create(
            {
                "name": "Valid Procurement Vendor",
            }
        )
        purchase = self.env["purchase.order"].create(
            {
                "partner_id": vendor.id,
                "company_id": company.id,
            }
        )
        product = self.env["product.product"].create(
            {
                "name": "Valid Procurement Product",
                "purchase_ok": True,
            }
        )
        purchase_line = self.env["purchase.order.line"].create(
            {
                "order_id": purchase.id,
                "product_id": product.id,
                "name": "Valid Procurement",
                "product_qty": 1,
                "uom_id": self.env.ref("uom.product_uom_unit").id,
                "price_unit": 100,
                "date_planned": "2026-11-25 09:00:00",
            }
        )

        commitment = self.env["ngo.funding.commitment"].create(
            {
                "purchase_line_id": purchase_line.id,
                "budget_line_id": budget_line.id,
            }
        )

        self.assertTrue(commitment.exists())
        self.assertEqual(commitment.company_id, company)
        self.assertEqual(commitment.grant_id, budget_line.grant_id)
        self.assertEqual(commitment.allocation_id, budget_line.allocation_id)
        self.assertEqual(commitment.currency_id, budget_line.currency_id)
        self.assertEqual(commitment.state, "open")

        # A commitment must retain its original purchase-line identity.
        from odoo.exceptions import UserError

        other_line = self.env["purchase.order.line"].create(
            {
                "order_id": purchase.id,
                "product_id": product.id,
                "name": "Another Procurement Line",
                "product_qty": 1,
                "uom_id": self.env.ref("uom.product_uom_unit").id,
                "price_unit": 50,
                "date_planned": "2026-11-25 09:00:00",
            }
        )

        with self.assertRaises(UserError):
            commitment.write({"purchase_line_id": other_line.id})

        self.assertEqual(commitment.purchase_line_id, purchase_line)

    def test_commitment_rejects_budget_reassignment(self):
        """An existing commitment cannot change its funding source."""
        from odoo.exceptions import UserError

        company = self.env.company
        original_budget = self._funding_budget_line(company, code="ORIGINAL")
        replacement_budget = self._funding_budget_line(company, code="REPLACEMENT")

        vendor = self.env["res.partner"].create(
            {
                "name": "Immutability Test Vendor",
            }
        )
        purchase = self.env["purchase.order"].create(
            {
                "partner_id": vendor.id,
                "company_id": company.id,
            }
        )
        product = self.env["product.product"].create(
            {
                "name": "Immutability Test Product",
                "purchase_ok": True,
            }
        )
        purchase_line = self.env["purchase.order.line"].create(
            {
                "order_id": purchase.id,
                "product_id": product.id,
                "name": "Immutability Test",
                "product_qty": 1,
                "uom_id": self.env.ref("uom.product_uom_unit").id,
                "price_unit": 100,
                "date_planned": "2026-11-25 09:00:00",
            }
        )

        commitment = self.env["ngo.funding.commitment"].create(
            {
                "purchase_line_id": purchase_line.id,
                "budget_line_id": original_budget.id,
            }
        )

        with self.assertRaises(UserError):
            commitment.write(
                {
                    "budget_line_id": replacement_budget.id,
                }
            )

        self.assertEqual(
            commitment.budget_line_id,
            original_budget,
        )

        with self.assertRaises(UserError):
            commitment.write({"expense_request_id": False})

    def test_internal_user_cannot_mutate_commitments(self):
        """Ordinary internal users have no commitment access."""
        from odoo.tests.common import new_test_user

        employee = new_test_user(
            self.env,
            login="ngo_procurement_acl_employee",
            groups="base.group_user",
        )

        Commitment = self.env["ngo.funding.commitment"].with_user(employee)

        for operation in ("read", "create", "write", "unlink"):
            self.assertFalse(
                Commitment.has_access(operation),
                f"Internal users must not have {operation} access",
            )

    def test_internal_user_cannot_read_other_company_commitments(self):
        """A Company A user must not see Company B commitments."""
        from odoo.exceptions import AccessError
        from odoo.tests.common import new_test_user

        company_a = self.env.company
        company_b = self.env["res.company"].create(
            {
                "name": "Procurement Visibility Company B",
                "currency_id": company_a.currency_id.id,
            }
        )

        budget_line = self._funding_budget_line(company_b, code="VISIBILITY")

        vendor = self.env["res.partner"].create(
            {
                "name": "Visibility Test Vendor",
            }
        )

        purchase = self.env["purchase.order"].create(
            {
                "partner_id": vendor.id,
                "company_id": company_b.id,
            }
        )

        product = self.env["product.product"].create(
            {
                "name": "Visibility Test Product",
                "purchase_ok": True,
            }
        )

        purchase_line = self.env["purchase.order.line"].create(
            {
                "order_id": purchase.id,
                "product_id": product.id,
                "name": "Visibility Test",
                "product_qty": 1,
                "uom_id": self.env.ref("uom.product_uom_unit").id,
                "price_unit": 100,
                "date_planned": "2026-11-25 09:00:00",
            }
        )

        commitment = self.env["ngo.funding.commitment"].create(
            {
                "purchase_line_id": purchase_line.id,
                "budget_line_id": budget_line.id,
            }
        )

        employee = new_test_user(
            self.env,
            login="ngo_procurement_company_reader",
            groups="ngo_projects.group_ngo_project_viewer",
            company_id=company_a.id,
            company_ids=[(6, 0, [company_a.id])],
        )

        restricted = (
            self.env["ngo.funding.commitment"]
            .with_user(employee)
            .with_context(allowed_company_ids=[company_a.id])
        )

        self.assertFalse(restricted.search([("id", "=", commitment.id)]))

        with self.assertRaises(AccessError):
            restricted.browse(commitment.id).read(["open_amount"])

    def test_internal_user_cannot_modify_commitment_records(self):
        """Normal employees cannot create, write or delete commitments."""
        from odoo.exceptions import AccessError
        from odoo.tests.common import new_test_user

        employee = new_test_user(
            self.env,
            login="ngo_procurement_mutation_reader",
            groups="base.group_user",
        )

        restricted = self.env["ngo.funding.commitment"].with_user(employee)

        with self.assertRaises(AccessError):
            restricted.create({})

        budget_line = self._funding_budget_line(self.env.company, code="ACL_TEST")

        vendor = self.env["res.partner"].create(
            {
                "name": "ACL Test Vendor",
            }
        )
        purchase = self.env["purchase.order"].create(
            {
                "partner_id": vendor.id,
                "company_id": self.env.company.id,
            }
        )
        product = self.env["product.product"].create(
            {
                "name": "ACL Test Product",
                "purchase_ok": True,
            }
        )
        purchase_line = self.env["purchase.order.line"].create(
            {
                "order_id": purchase.id,
                "product_id": product.id,
                "name": "ACL Test Purchase",
                "product_qty": 1,
                "uom_id": self.env.ref("uom.product_uom_unit").id,
                "price_unit": 100,
                "date_planned": "2026-11-25 09:00:00",
            }
        )

        commitment = self.env["ngo.funding.commitment"].create(
            {
                "purchase_line_id": purchase_line.id,
                "budget_line_id": budget_line.id,
            }
        )

        restricted_record = commitment.with_user(employee)

        with self.assertRaises(AccessError):
            restricted_record.write({"state": "closed"})

        with self.assertRaises(AccessError):
            restricted_record.unlink()

        self.assertTrue(commitment.exists())
        self.assertEqual(commitment.state, "open")

    def test_commitment_rejects_negative_financial_balances(self):
        """Financial balances must not contain negative values."""
        from odoo.exceptions import ValidationError

        company = self.env.company
        budget_line = self._funding_budget_line(company, code="NEGATIVE")

        vendor = self.env["res.partner"].create(
            {
                "name": "Negative Balance Test Vendor",
            }
        )
        purchase = self.env["purchase.order"].create(
            {
                "partner_id": vendor.id,
                "company_id": company.id,
            }
        )
        product = self.env["product.product"].create(
            {
                "name": "Negative Balance Test Product",
                "purchase_ok": True,
            }
        )
        purchase_line = self.env["purchase.order.line"].create(
            {
                "order_id": purchase.id,
                "product_id": product.id,
                "name": "Negative Balance Test",
                "product_qty": 1,
                "uom_id": self.env.ref("uom.product_uom_unit").id,
                "price_unit": 100,
                "date_planned": "2026-11-25 09:00:00",
            }
        )

        commitment = self.env["ngo.funding.commitment"].create(
            {
                "purchase_line_id": purchase_line.id,
                "budget_line_id": budget_line.id,
            }
        )

        for field in (
            "committed_amount",
            "released_amount",
            "open_amount",
            "overbilled_amount",
        ):
            with self.subTest(field=field):
                with self.assertRaises(ValidationError):
                    with self.env.cr.savepoint():
                        commitment.write({field: -1})

    def test_unapproved_purchase_orders_have_no_commitments(self):
        """Draft and approval-pending POs must not reserve NGO funding."""
        company = self.env.company
        company.write(
            {
                "po_double_validation": "two_step",
                "po_double_validation_amount": 1,
            }
        )

        budget_line = self._funding_budget_line(company, code="LIFECYCLE")
        order, line = self._purchase_line(company, price=100)

        Commitment = self.env["ngo.funding.commitment"]
        domain = [("purchase_line_id", "=", line.id)]

        self.assertEqual(order.state, "draft")
        self.assertFalse(Commitment.search(domain))

        from odoo.tests.common import new_test_user

        purchaser = new_test_user(
            self.env,
            login="ngo_procurement_lifecycle_purchaser",
            groups="purchase.group_purchase_user",
            company_id=company.id,
            company_ids=[(6, 0, [company.id])],
        )

        order.with_user(purchaser).button_confirm()

        self.assertEqual(order.state, "to approve")
        self.assertFalse(
            Commitment.search(domain),
            "An unapproved PO must not create a funding commitment.",
        )
        self.assertTrue(budget_line.exists())

    def test_purchase_manager_approves_pending_order(self):
        """An authorized manager can approve a pending purchase order."""
        from odoo.tests.common import new_test_user

        company = self.env.company
        company.write(
            {
                "po_double_validation": "two_step",
                "po_double_validation_amount": 1,
            }
        )

        order, line = self._purchase_line(company, price=100)

        purchaser = new_test_user(
            self.env,
            login="ngo_procurement_approval_purchaser",
            groups="purchase.group_purchase_user",
            company_id=company.id,
            company_ids=[(6, 0, [company.id])],
        )
        manager = new_test_user(
            self.env,
            login="ngo_procurement_approval_manager",
            groups="purchase.group_purchase_manager",
            company_id=company.id,
            company_ids=[(6, 0, [company.id])],
        )

        order.with_user(purchaser).button_confirm()
        self.assertEqual(order.state, "to approve")

        # A purchaser must not approve an above-threshold PO.
        order.with_user(purchaser).button_approve()
        self.assertEqual(
            order.state,
            "to approve",
            "Non-managers must not bypass two-step approval.",
        )

        order.with_user(manager).button_approve()
        self.assertEqual(order.state, "purchase")

        self.assertFalse(
            self.env["ngo.funding.commitment"].search(
                [
                    ("purchase_line_id", "=", line.id),
                ]
            ),
            "Commitment creation is not enabled until funding policy is approved.",
        )

    def test_commitment_when_purchase_currency_differs_rejects_attribution(self):
        from odoo.exceptions import ValidationError

        company = self.env.company
        budget = self._funding_budget_line(company, code="FX-MISMATCH")
        order, line = self._purchase_line(company)
        currency = self.env.ref("base.EUR")
        if currency == company.currency_id:
            currency = self.env.ref("base.USD")
        order.currency_id = currency
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self.env["ngo.funding.commitment"].create(
                {"purchase_line_id": line.id, "budget_line_id": budget.id}
            )
