import importlib.util
from pathlib import Path

from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.addons.ngo_expenses.tests.common import FundingCase
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import new_test_user


@tagged("post_install", "-at_install")
class TestCommitmentTracking(AccountTestInvoicingCommon, FundingCase):
    """NGO-27: confirmed linked orders carry their reservation as commitments."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(su=True)
        companies = [(6, 0, [cls.company_a.id])]
        cls.purchase_user = new_test_user(
            cls.env,
            login="ngo27_purchase_user",
            groups="purchase.group_purchase_user",
            company_id=cls.company_a.id,
            company_ids=companies,
        )
        cls.purchase_manager = new_test_user(
            cls.env,
            login="ngo27_purchase_manager",
            groups="purchase.group_purchase_manager",
            company_id=cls.company_a.id,
            company_ids=companies,
        )
        cls.bill_approver = new_test_user(
            cls.env,
            login="ngo27_bill_approver",
            groups="ngo_projects.group_funding_approver,account.group_account_invoice",
            company_id=cls.company_a.id,
            company_ids=companies,
        )

    def _approved_expense(self):
        grant = self._grant()
        project = self._project(code="NGO27-PROJECT")
        self._approved_budget_line(grant, project, amount=100)
        request = self._expense(
            grant=grant,
            project=project,
            user=self.requester,
            vendor_id=self.vendor.id,
        )
        request.with_user(self.requester).action_submit()
        request.with_user(self.expense_manager).action_approve()
        request.with_user(self.expense_grant_approver).action_approve()
        return request

    def _as(self, order, user):
        return order.with_user(user).with_context(allowed_company_ids=user.company_ids.ids)

    def _line(self, order, price_unit, tax=None):
        product = self.env["product.product"].create(
            {"name": "NGO-27 Product", "purchase_ok": True}
        )
        return self.env["purchase.order.line"].create(
            {
                "order_id": order.id,
                "product_id": product.id,
                "name": "NGO-27 Line",
                "product_qty": 1,
                "uom_id": self.env.ref("uom.product_uom_unit").id,
                "price_unit": price_unit,
                "tax_ids": [(6, 0, tax.ids if tax else [])],
                "date_planned": "2026-11-25 09:00:00",
            }
        )

    def _linked_order(self, request, prices):
        order = self.env["purchase.order"].create(
            {"partner_id": self.vendor.id, "company_id": self.company_a.id}
        )
        order.write({"ngo_expense_request_id": request.id})
        for price in prices:
            self._line(order, price)
        return order

    def _reservation(self, request):
        return self.env["ngo.funding.reservation"].search([("expense_request_id", "=", request.id)])

    def _commitments(self, order):
        return self.env["ngo.funding.commitment"].search(
            [("purchase_line_id", "in", order.order_line.ids)]
        )

    def _figures(self, request):
        line = self._reservation(request).budget_line_id
        values = self.env["ngo.budget.availability"]._availability_for_lines(line)["lines"][line.id]
        return values["open"], values["actual"], values["available"]

    def _attribute_bill(self, request, order, amount):
        commitment = self._commitments(order)[:1]
        expense_account = self.env["account.account"].search(
            [
                ("company_ids", "in", self.company_a.id),
                ("account_type", "in", ["expense", "expense_direct_cost", "expense_depreciation"]),
            ],
            limit=1,
        )
        bill = self._create_invoice(
            move_type="in_invoice",
            company_id=self.company_a,
            invoice_line_ids=[
                self._prepare_invoice_line(
                    name="NGO-27 bill",
                    price_unit=amount,
                    account_id=expense_account.id,
                    tax_ids=[],
                )
            ],
        )
        bill.action_post()
        self.env["ngo.funding.bill.attribution"].with_user(self.bill_approver).action_attribute(
            bill.invoice_line_ids.id,
            commitment.budget_line_id.id,
            commitment_id=commitment.id,
        )

    def test_confirm_when_linked_order_creates_commitment_and_counts_once(self):
        request = self._approved_expense()
        order = self._linked_order(request, [50])
        self.assertEqual(self._figures(request), (50, 0, 50))

        self._as(order, self.purchase_user).button_confirm()

        commitment = self._commitments(order)
        self.assertEqual(commitment.expense_request_id, request)
        self.assertEqual(commitment.budget_line_id, self._reservation(request).budget_line_id)
        self.assertEqual(commitment.open_amount, 50)
        self.assertEqual(self._figures(request), (50, 0, 50))

    def test_confirm_when_order_below_reservation_frees_remainder(self):
        request = self._approved_expense()
        order = self._linked_order(request, [30])

        self._as(order, self.purchase_user).button_confirm()

        self.assertEqual(self._reservation(request).amount, 50)
        self.assertEqual(self._figures(request), (30, 0, 70))

    def test_confirm_when_repeated_creates_no_duplicate_commitments(self):
        request = self._approved_expense()
        order = self._linked_order(request, [20, 10])
        self._as(order, self.purchase_user).button_confirm()

        order._sync_ngo_commitments()
        self._as(order, self.purchase_manager).write({"state": "purchase"})

        self.assertEqual(len(self._commitments(order)), 2)
        self.assertEqual(self._figures(request), (30, 0, 70))

    def test_confirm_when_purchase_manager_writes_state_directly_creates_commitment(self):
        request = self._approved_expense()
        order = self._linked_order(request, [50])

        self._as(order, self.purchase_manager).write({"state": "purchase"})

        self.assertEqual(self._commitments(order).open_amount, 50)
        self.assertEqual(self._figures(request), (50, 0, 50))

    def test_commitments_when_taxed_multi_line_order_reconcile_within_line_rounding(self):
        request = self._approved_expense()
        tax = self.env["account.tax"].create(
            {
                "name": "NGO-27 purchase tax",
                "amount": 5,
                "amount_type": "percent",
                "type_tax_use": "purchase",
                "company_id": self.company_a.id,
            }
        )
        order = self._linked_order(request, [])
        for price in (7.33, 7.33, 7.34):
            self._line(order, price, tax=tax)

        self._as(order, self.purchase_user).button_confirm()

        commitments = self._commitments(order)
        self.assertEqual(len(commitments), 3)
        # Odoo rounds tax per line for commitments but on the whole order for amount_total,
        # so the two may differ by at most one cent per line.
        gap = abs(order.amount_total - sum(commitments.mapped("committed_amount")))
        self.assertLessEqual(gap, 0.01 * len(commitments))
        self.assertEqual(self._figures(request)[0], sum(commitments.mapped("open_amount")))

    def test_cancel_when_order_confirmed_restores_reservation_exposure(self):
        request = self._approved_expense()
        order = self._linked_order(request, [30])
        self._as(order, self.purchase_user).button_confirm()

        self._as(order, self.purchase_manager).button_cancel()

        self.assertEqual(self._commitments(order).open_amount, 0)
        self.assertEqual(self._figures(request), (50, 0, 50))

    def test_reconfirm_when_cancelled_order_reset_to_draft_reuses_commitments(self):
        request = self._approved_expense()
        order = self._linked_order(request, [30])
        self._as(order, self.purchase_user).button_confirm()
        self._as(order, self.purchase_manager).button_cancel()
        self._as(order, self.purchase_manager).button_draft()

        self._as(order, self.purchase_user).button_confirm()

        self.assertEqual(len(self._commitments(order)), 1)
        self.assertEqual(self._figures(request), (30, 0, 70))

    def test_cancel_when_partially_billed_reserves_only_unbilled_balance(self):
        request = self._approved_expense()
        order = self._linked_order(request, [50])
        self._as(order, self.purchase_user).button_confirm()
        self._attribute_bill(request, order, 20)
        self.assertEqual(self._reservation(request).open_amount, 0)
        self.assertEqual(self._figures(request), (30, 20, 50))

        # Odoo's own cancel blocks posted bills; a direct write exercises the defensive path.
        order.write({"state": "cancel"})

        self.assertEqual(self._commitments(order).open_amount, 0)
        self.assertEqual(self._reservation(request).open_amount, 30)
        self.assertEqual(self._figures(request), (30, 20, 50))

    def test_confirm_when_replacement_after_partial_billing_rejects_overrun(self):
        request = self._approved_expense()
        order = self._linked_order(request, [50])
        self._as(order, self.purchase_user).button_confirm()
        self._attribute_bill(request, order, 20)
        order.write({"state": "cancel"})
        replacement = self._linked_order(request, [50])

        with self.assertRaisesRegex(ValidationError, "already billed on earlier orders"):
            self._as(replacement, self.purchase_user).button_confirm()
        self.assertEqual(replacement.state, "draft")
        self.assertEqual(self._figures(request), (30, 20, 50))

        replacement.order_line.write({"price_unit": 30})
        self._as(replacement, self.purchase_user).button_confirm()

        self.assertEqual(self._figures(request), (30, 20, 50))

    def test_migration_when_confirmed_order_has_no_commitments_backfills_them(self):
        request = self._approved_expense()
        order = self._linked_order(request, [20, 10])
        self._as(order, self.purchase_user).button_confirm()
        # Raw SQL on purpose: reproduce an order confirmed under NGO-26, before commitments.
        self.env.flush_all()
        self.env.cr.execute(
            "DELETE FROM ngo_funding_commitment WHERE purchase_line_id IN %s",
            [tuple(order.order_line.ids)],
        )
        self.env.invalidate_all()
        path = Path(__file__).parents[1] / "migrations" / "20.0.1.5.0" / "post-migration.py"
        spec = importlib.util.spec_from_file_location("ngo27_post_migration", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        module.migrate(self.env.cr, "20.0.1.4.0")
        module.migrate(self.env.cr, "20.0.1.4.0")
        self.env.invalidate_all()

        self.assertEqual(len(self._commitments(order)), 2)
        self.assertEqual(self._figures(request), (30, 0, 70))

    def test_close_when_partially_billed_releases_only_unconsumed_amount(self):
        request = self._approved_expense()
        order = self._linked_order(request, [50])
        self._as(order, self.purchase_user).button_confirm()
        self._attribute_bill(request, order, 20)

        commitment = self._commitments(order)
        commitment.with_user(self.bill_approver).action_close("Vendor delivered less")

        self.assertEqual(self._figures(request), (0, 20, 80))

    def test_line_added_after_confirmation_when_within_reservation_gets_commitment(self):
        request = self._approved_expense()
        order = self._linked_order(request, [30])
        self._as(order, self.purchase_user).button_confirm()

        self._line(order, 10)

        self.assertEqual(len(self._commitments(order)), 2)
        self.assertEqual(self._figures(request), (40, 0, 60))

    def test_commitment_create_when_purchase_user_calls_directly_raises_access_error(self):
        request = self._approved_expense()
        order = self._linked_order(request, [50])
        self._as(order, self.purchase_user).button_confirm()
        budget_line = self._reservation(request).budget_line_id
        plain_order = self.env["purchase.order"].create(
            {"partner_id": self.vendor.id, "company_id": self.company_a.id}
        )
        extra = self._line(plain_order, 1)

        with self.assertRaises(AccessError):
            self.env["ngo.funding.commitment"].with_user(self.purchase_user).create(
                {"purchase_line_id": extra.id, "budget_line_id": budget_line.id}
            )
