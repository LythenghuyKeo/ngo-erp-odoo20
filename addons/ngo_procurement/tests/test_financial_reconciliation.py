import importlib.util
from pathlib import Path

from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.addons.ngo_expenses.tests.common import FundingCase
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import new_test_user


@tagged("post_install", "-at_install")
class TestFinancialReconciliation(AccountTestInvoicingCommon, FundingCase):
    """NGO-28: each financial event moves the budget once, and the figures reconcile.

    Every step asserts the (open, actual, available) triple against a USD 100 budget line, so a
    double count shows up as a wrong number at the step that caused it. The end of each scenario
    also compares the aggregate with independent sums of the stored rows.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(su=True)
        companies = [(6, 0, [cls.company_a.id])]
        cls.purchase_user = new_test_user(
            cls.env,
            login="ngo28_purchase_user",
            groups="purchase.group_purchase_user",
            company_id=cls.company_a.id,
            company_ids=companies,
        )
        cls.funding_approver_28 = new_test_user(
            cls.env,
            login="ngo28_funding_approver",
            groups="ngo_projects.group_funding_approver,account.group_account_invoice",
            company_id=cls.company_a.id,
            company_ids=companies,
        )

    def _approved_expense(self, amount=50):
        grant = self._grant()
        project = self._project(code="NGO28-PROJECT")
        self._approved_budget_line(grant, project, amount=100)
        request = self._expense(
            grant=grant,
            project=project,
            user=self.requester,
            vendor_id=self.vendor.id,
            amount=amount,
        )
        request.with_user(self.requester).action_submit()
        request.with_user(self.expense_manager).action_approve()
        request.with_user(self.expense_grant_approver).action_approve()
        return request

    def _as(self, order, user):
        return order.with_user(user).with_context(allowed_company_ids=user.company_ids.ids)

    def _linked_order(self, request, prices):
        order = self.env["purchase.order"].create(
            {"partner_id": self.vendor.id, "company_id": self.company_a.id}
        )
        order.write({"ngo_expense_request_id": request.id})
        product = self.env["product.product"].create(
            {"name": "NGO-28 Product", "purchase_ok": True}
        )
        for price in prices:
            self.env["purchase.order.line"].create(
                {
                    "order_id": order.id,
                    "product_id": product.id,
                    "name": "NGO-28 Line",
                    "product_qty": 1,
                    "uom_id": self.env.ref("uom.product_uom_unit").id,
                    "price_unit": price,
                    "tax_ids": [(6, 0, [])],
                    "date_planned": "2026-11-25 09:00:00",
                }
            )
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

    def _attribute_bill(self, order, amount):
        commitment = self._commitments(order)[:1]
        account = self.env["account.account"].search(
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
                    name="NGO-28 bill", price_unit=amount, account_id=account.id, tax_ids=[]
                )
            ],
        )
        bill.action_post()
        self.env["ngo.funding.bill.attribution"].with_user(
            self.funding_approver_28
        ).action_attribute(
            bill.invoice_line_ids.id,
            commitment.budget_line_id.id,
            commitment_id=commitment.id,
        )

    def _assert_reconciled(self, request):
        """Compare the aggregate figures with independent sums of the stored rows."""
        line = self._reservation(request).budget_line_id
        open_amount, actual, available = self._figures(request)
        reservations = self.env["ngo.funding.reservation"].search(
            [("budget_line_id", "=", line.id)]
        )
        commitments = self.env["ngo.funding.commitment"].search([("budget_line_id", "=", line.id)])
        attributions = self.env["ngo.funding.bill.attribution"].search(
            [("budget_line_id", "=", line.id)]
        )
        self.assertEqual(
            open_amount,
            sum(reservations.mapped("open_amount")) + sum(commitments.mapped("open_amount")),
        )
        self.assertEqual(actual, sum(attributions.mapped("amount")))
        self.assertGreaterEqual(available, 0)

    def test_ledger_when_event_sequence_runs_reconciles_at_every_step(self):
        request = self._approved_expense()
        self.assertEqual(self._figures(request), (50, 0, 50), "reserve")

        order = self._linked_order(request, [30, 20])
        self.assertEqual(self._figures(request), (50, 0, 50), "link does not move money")

        self._as(order, self.purchase_user).button_confirm()
        self.assertEqual(self._figures(request), (50, 0, 50), "commitments replace the reservation")
        self.assertEqual(self._reservation(request).open_amount, 0)

        self._attribute_bill(order, 20)
        self.assertEqual(self._figures(request), (30, 20, 50), "billing moves open to actual once")

        self._assert_reconciled(request)

    def test_ledger_when_replacement_after_partial_billing_reconciles(self):
        request = self._approved_expense()
        order = self._linked_order(request, [50])
        self._as(order, self.purchase_user).button_confirm()
        self._attribute_bill(order, 20)
        # Odoo's own cancel blocks posted bills; a direct write exercises the defensive path.
        order.write({"state": "cancel"})
        self.assertEqual(self._figures(request), (30, 20, 50), "billed money is not reserved twice")

        replacement = self._linked_order(request, [30])
        self._as(replacement, self.purchase_user).button_confirm()

        self.assertEqual(self._figures(request), (30, 20, 50))
        self._assert_reconciled(request)

    def test_confirm_when_order_equals_reservation_succeeds_and_one_cent_over_is_rejected(self):
        request = self._approved_expense()
        exact = self._linked_order(request, [50])
        self._as(exact, self.purchase_user).button_confirm()
        self.assertEqual(self._figures(request), (50, 0, 50))
        exact.write({"state": "cancel"})

        over = self._linked_order(request, [50.01])
        with self.assertRaises(ValidationError):
            self._as(over, self.purchase_user).button_confirm()

        self.assertEqual(over.state, "draft")
        self.assertEqual(self._figures(request), (50, 0, 50), "a rejected confirm moves no money")

    def test_confirm_when_rejected_leaves_no_commitments_behind(self):
        request = self._approved_expense()
        over = self._linked_order(request, [60])

        with self.assertRaises(ValidationError):
            self._as(over, self.purchase_user).button_confirm()

        self.assertFalse(self._commitments(over))
        self.assertEqual(self._reservation(request).open_amount, 50)
        self.assertEqual(self._figures(request), (50, 0, 50))

    def test_release_when_funding_approver_skips_ui_after_confirmation_is_rejected(self):
        request = self._approved_expense()
        order = self._linked_order(request, [50])
        self._as(order, self.purchase_user).button_confirm()

        with self.assertRaisesRegex(UserError, "Cancel the active RFQ"):
            self._reservation(request).with_user(self.funding_approver_28).action_release(
                "Direct call"
            )

        self.assertEqual(self._figures(request), (50, 0, 50))

    def test_release_when_purchase_user_calls_directly_raises_access_error(self):
        request = self._approved_expense()

        with self.assertRaises(AccessError):
            self._reservation(request).with_user(self.purchase_user).action_release("Not mine")

        self.assertEqual(self._reservation(request).state, "reserved")

    def _cancelled_after_partial_billing(self):
        request = self._approved_expense()
        order = self._linked_order(request, [50])
        self._as(order, self.purchase_user).button_confirm()
        self._attribute_bill(order, 20)
        # Odoo's own cancel blocks posted bills; a direct write exercises the defensive path.
        order.write({"state": "cancel"})
        return request

    def test_release_when_partly_billed_frees_only_the_unbilled_part(self):
        request = self._cancelled_after_partial_billing()
        self.assertEqual(self._figures(request), (30, 20, 50))
        reservation = self._reservation(request)

        reservation.with_user(self.funding_approver_28).action_release(
            "Scope reduced", amount=10, expected_open_amount=30
        )

        self.assertEqual(self._figures(request), (20, 20, 60))
        self.assertEqual((reservation.state, reservation.released_amount), ("reserved", 10))
        self._assert_reconciled(request)

    def test_release_when_remainder_released_after_billing_keeps_billed_as_actual(self):
        request = self._cancelled_after_partial_billing()
        reservation = self._reservation(request)

        reservation.with_user(self.funding_approver_28).action_release("Request withdrawn")

        self.assertEqual(self._figures(request), (0, 20, 80))
        self.assertEqual(reservation.released_amount, 30)
        self.assertEqual(request.state, "reservation_released")
        with self.assertRaises(UserError):
            reservation.with_user(self.funding_approver_28).action_release("Again")
        self.assertEqual(self._figures(request), (0, 20, 80), "a repeat release frees nothing")
        self._assert_reconciled(request)

    def test_confirm_when_replacement_exceeds_balance_after_partial_release_is_rejected(self):
        request = self._cancelled_after_partial_billing()
        self._reservation(request).with_user(self.funding_approver_28).action_release(
            "Scope reduced", amount=10
        )

        too_big = self._linked_order(request, [21])
        with self.assertRaises(ValidationError):
            self._as(too_big, self.purchase_user).button_confirm()
        too_big.write({"state": "cancel"})
        fits = self._linked_order(request, [20])
        self._as(fits, self.purchase_user).button_confirm()

        self.assertEqual(self._figures(request), (20, 20, 60))
        self._assert_reconciled(request)

    def test_release_when_partial_and_order_is_active_is_rejected(self):
        request = self._approved_expense()
        order = self._linked_order(request, [30])
        self._as(order, self.purchase_user).button_confirm()

        with self.assertRaisesRegex(UserError, "Cancel the active RFQ"):
            self._reservation(request).with_user(self.funding_approver_28).action_release(
                "Direct call", amount=10
            )

        self.assertEqual(self._reservation(request).released_amount, 0)

    def test_migration_when_released_reservation_has_no_history_records_amount_freed(self):
        request = self._cancelled_after_partial_billing()
        reservation = self._reservation(request)
        reservation.with_user(self.funding_approver_28).action_release("Request withdrawn")
        # Raw SQL on purpose: reproduce a reservation released before releases were itemised.
        self.env.flush_all()
        self.env.cr.execute(
            "DELETE FROM ngo_funding_reservation_release WHERE reservation_id = %s",
            [reservation.id],
        )
        self.env.invalidate_all()
        path = Path(__file__).parents[1] / "migrations" / "20.0.1.6.0" / "post-migration.py"
        spec = importlib.util.spec_from_file_location("ngo30_post_migration", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        module.migrate(self.env.cr, "20.0.1.5.0")
        module.migrate(self.env.cr, "20.0.1.5.0")
        self.env.invalidate_all()

        self.assertEqual(reservation.release_ids.mapped("amount"), [30])
        self.assertEqual(reservation.released_amount, 30)
        self.assertEqual(self._figures(request), (0, 20, 80))
