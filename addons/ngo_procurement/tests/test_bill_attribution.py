from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import new_test_user

from .common import ProcurementCase


@tagged("post_install", "-at_install")
class TestBillAttribution(AccountTestInvoicingCommon, ProcurementCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(su=True)

    def test_attribution_when_vendor_bill_posts_counts_recorded_tax_and_credit(self):
        company = self.env.company
        budget = self._funding_budget_line(company, code="TAX-BILL")
        approver = new_test_user(
            self.env,
            login="ngo_bill_approver",
            groups="ngo_projects.group_funding_approver,account.group_account_invoice",
            company_id=company.id,
            company_ids=[(6, 0, company.ids)],
        )
        grant_approver = new_test_user(
            self.env,
            login="ngo_bill_grant_approver",
            groups="ngo_grants.group_grant_approver",
            company_id=company.id,
            company_ids=[(6, 0, company.ids)],
        )
        viewer = new_test_user(
            self.env,
            login="ngo_bill_viewer",
            groups="ngo_projects.group_ngo_project_viewer",
            company_id=company.id,
            company_ids=[(6, 0, company.ids)],
        )
        grant = budget.grant_id.with_user(grant_approver)
        grant.action_submit()
        grant.action_approve()
        budget.allocation_id.with_user(approver).action_approve()
        budget.with_user(approver).action_approve()
        bill = self._create_invoice(
            move_type="in_invoice",
            company_id=company,
            invoice_line_ids=[
                self._prepare_invoice_line(
                    name="Taxed vendor line",
                    price_unit=50,
                    account_id=self.company_data["default_account_expense"],
                    tax_ids=self.company_data["default_tax_purchase"],
                )
            ],
        )
        line = bill.invoice_line_ids
        model = self.env["ngo.funding.bill.attribution"].sudo()
        with self.assertRaises(AccessError):
            model.with_user(viewer).action_attribute(line.id, budget.id)
        model.with_user(approver).action_attribute(line.id, budget.id)
        attribution = model.search([("move_line_id", "=", line.id)])
        self.assertEqual(attribution.amount, 0)
        service = self.env["ngo.budget.availability"].with_user(viewer)
        self.assertEqual(
            service.get_availability(line_ids=[budget.id])["lines"][budget.id]["actual"], 0
        )

        bill.action_post()

        self.assertGreater(line.price_total, line.price_subtotal)
        self.assertEqual(attribution.amount, line.price_total)
        credit = self._create_invoice(
            move_type="in_refund",
            company_id=company,
            invoice_line_ids=[
                self._prepare_invoice_line(
                    name="Taxed vendor credit",
                    price_unit=10,
                    account_id=line.account_id,
                    tax_ids=line.tax_ids,
                )
            ],
            partner_id=bill.partner_id,
            post=True,
        )
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            model.with_user(approver).action_attribute(credit.invoice_line_ids.id, budget.id)
        model.with_user(approver).action_attribute(
            credit.invoice_line_ids.id, budget.id, original_id=attribution.id
        )
        credit_attribution = model.search([("move_line_id", "=", credit.invoice_line_ids.id)])
        self.assertEqual(credit_attribution.amount, -credit.invoice_line_ids.price_total)
        record_count = model.search_count([])
        modified = budget.write_date
        values = service.get_availability(line_ids=[budget.id])["lines"][budget.id]
        self.assertEqual(values["actual"], attribution.amount + credit_attribution.amount)
        self.assertEqual(values["available"], budget.amount - values["actual"])
        self.assertEqual(model.search_count([]), record_count)
        self.assertEqual(budget.write_date, modified)
