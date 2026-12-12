from odoo import Command, fields
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.addons.ngo_projects.tests.common import FundingCase
from odoo.exceptions import AccessError
from odoo.tests import tagged
from odoo.tests.common import new_test_user


@tagged("post_install", "-at_install")
class TestGrantBudgetOverview(AccountTestInvoicingCommon, FundingCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(su=True)

    def _approved_budget_lines(self, amounts):
        total_amount = sum(amounts)
        grant = self._grant(amount=total_amount)
        project = self._project(budget=total_amount)
        allocation = self._allocation(
            grant=grant,
            project=project,
            amount=total_amount,
        )
        self._as_approver(allocation).action_approve()

        categories = self._model(
            "ngo.budget.category",
            self.grant_manager,
            self.company_a,
        ).create(
            [
                {
                    "code": f"NGO24_CATEGORY_{index}",
                    "name": f"NGO-24 Category {index}",
                    "description": "Grant budget overview test category",
                    "company_id": self.company_a.id,
                }
                for index in range(len(amounts))
            ]
        )
        lines = self.env["ngo.budget.line"].create(
            [
                {
                    "allocation_id": allocation.id,
                    "category_id": category.id,
                    "amount": amount,
                }
                for category, amount in zip(categories, amounts, strict=True)
            ]
        )
        self._as_approver(lines).action_approve()
        return grant, project, categories, lines

    def _wizard(self, values=None):
        return self._model("ngo.grant.budget.overview.wizard", self.viewer).create(values or {})

    def test_overview_when_current_snapshot_has_commitment_and_actual_matches_totals(self):
        grant, project, categories, lines = self._approved_budget_lines([1000])
        budget_line = lines
        order = self.env["purchase.order"].create(
            {
                "partner_id": self.env["res.partner"].create({"name": "NGO-24 Overview Vendor"}).id,
                "company_id": self.company_a.id,
            }
        )
        product = self.env["product.product"].create(
            {"name": "NGO-24 Overview Product", "purchase_ok": True}
        )
        purchase_line = self.env["purchase.order.line"].create(
            {
                "order_id": order.id,
                "product_id": product.id,
                "name": "NGO-24 Overview Commitment",
                "product_qty": 1,
                "uom_id": self.env.ref("uom.product_uom_unit").id,
                "price_unit": 50,
                "date_planned": "2026-11-25 09:00:00",
            }
        )
        order.button_confirm()
        commitment = self.env["ngo.funding.commitment"].create(
            {
                "purchase_line_id": purchase_line.id,
                "budget_line_id": budget_line.id,
            }
        )
        expense_account = self.env["account.account"].search(
            [
                ("company_ids", "in", self.company_a.id),
                (
                    "account_type",
                    "in",
                    ["expense", "expense_direct_cost", "expense_depreciation"],
                ),
            ],
            limit=1,
        )
        self.assertTrue(expense_account)
        bill = self._create_invoice(
            move_type="in_invoice",
            company_id=self.company_a,
            invoice_line_ids=[
                self._prepare_invoice_line(
                    name="NGO-24 Overview Actual",
                    price_unit=20,
                    account_id=expense_account.id,
                    tax_ids=[],
                )
            ],
        )
        bill.action_post()
        approver = new_test_user(
            self.env,
            login="ngo24_budget_overview_approver",
            groups="ngo_projects.group_funding_approver,account.group_account_invoice",
            company_id=self.company_a.id,
            company_ids=[(6, 0, [self.company_a.id])],
        )
        self.env["ngo.funding.bill.attribution"].with_user(approver).action_attribute(
            bill.invoice_line_ids.id,
            budget_line.id,
            commitment_id=commitment.id,
        )

        self.env.flush_all()
        attribution = self.env["ngo.funding.bill.attribution"].search(
            [("move_line_id", "=", bill.invoice_line_ids.id)]
        )
        expected_actual = attribution.amount
        expected_open = commitment.open_amount
        budget_write_date = budget_line.write_date
        commitment_write_date = commitment.write_date
        wizard = self._wizard(
            {
                "grant_ids": [Command.set(grant.ids)],
                "project_ids": [Command.set(project.ids)],
                "category_ids": [Command.set(categories.ids)],
            }
        )

        wizard.action_refresh()

        self.assertEqual(wizard.company_id, self.company_a)
        self.assertEqual(wizard.snapshot_date, fields.Date.context_today(wizard))
        self.assertTrue(wizard.has_refreshed)
        self.assertTrue(wizard.has_results)
        self.assertEqual(len(wizard.line_ids), 1)
        report_line = wizard.line_ids
        self.assertEqual(report_line.budget, 1000)
        self.assertEqual(report_line.open_commitments, expected_open)
        self.assertEqual(report_line.posted_actuals, expected_actual)
        self.assertEqual(
            report_line.available_balance,
            budget_line.amount - expected_open - expected_actual,
        )
        self.assertEqual(report_line.currency_id, self.company_a.currency_id)
        self.assertEqual(len(wizard.total_ids), 1)
        total = wizard.total_ids
        self.assertEqual(total.budget, 1000)
        self.assertEqual(total.open_commitments, expected_open)
        self.assertEqual(total.posted_actuals, expected_actual)
        self.assertEqual(
            total.available_balance,
            budget_line.amount - expected_open - expected_actual,
        )

        self.env.flush_all()
        self.assertEqual(budget_line.write_date, budget_write_date)
        self.assertEqual(commitment.write_date, commitment_write_date)

    def test_overview_when_category_filter_is_selected_returns_only_matching_budget(self):
        grant, project, categories, lines = self._approved_budget_lines([70, 30])
        wizard = self._wizard(
            {
                "grant_ids": [Command.set(grant.ids)],
                "project_ids": [Command.set(project.ids)],
                "category_ids": [Command.set(categories[:1].ids)],
            }
        )

        wizard.action_refresh()

        self.assertEqual(wizard.line_ids.mapped("budget_line_id"), lines[:1])
        self.assertEqual(len(wizard.total_ids), 1)
        self.assertEqual(wizard.total_ids.budget, 70)
        self.assertEqual(wizard.total_ids.available_balance, 70)

    def test_overview_when_no_budget_matches_selection_shows_empty_result(self):
        grant = self._grant()
        wizard = self._wizard({"grant_ids": [Command.set(grant.ids)]})

        wizard.action_refresh()

        self.assertTrue(wizard.has_refreshed)
        self.assertFalse(wizard.has_results)
        self.assertFalse(wizard.line_ids)
        self.assertFalse(wizard.total_ids)

    def test_overview_when_clearing_filters_removes_transient_results(self):
        grant, project, categories, _lines = self._approved_budget_lines([100])
        wizard = self._wizard(
            {
                "grant_ids": [Command.set(grant.ids)],
                "project_ids": [Command.set(project.ids)],
                "category_ids": [Command.set(categories.ids)],
            }
        )
        wizard.action_refresh()

        wizard.action_clear_filters()

        self.assertFalse(wizard.grant_ids)
        self.assertFalse(wizard.project_ids)
        self.assertFalse(wizard.category_ids)
        self.assertFalse(wizard.line_ids)
        self.assertFalse(wizard.total_ids)
        self.assertFalse(wizard.has_refreshed)

    def test_overview_when_non_viewer_creates_wizard_is_denied(self):
        wizard_model = self.env["ngo.grant.budget.overview.wizard"].with_user(self.employee)

        with self.assertRaises(AccessError):
            wizard_model.create({})
