"""Shared funding fixtures for NGO procurement tests."""

from odoo.tests.common import TransactionCase


class ProcurementCase(TransactionCase):
    def _funding_budget_line(self, company, code="PROC-TEST"):
        donor = self.env["res.partner"].create(
            {
                "name": f"Procurement Donor {code}",
                "is_donor": True,
            }
        )

        grant = self.env["ngo.grant"].create(
            {
                "name": f"Procurement Grant {code}",
                "donor_id": donor.id,
                "amount": 1000,
                "company_id": company.id,
                "currency_id": company.currency_id.id,
                "agreement_reference": f"PROC-{code}",
                "start_date": "2026-01-01",
                "end_date": "2026-12-31",
            }
        )

        from odoo.tests.common import new_test_user

        manager = new_test_user(
            self.env,
            login=f"procurement_manager_{code.lower()}",
            groups="ngo_projects.group_ngo_project_manager",
            company_id=company.id,
            company_ids=[(6, 0, [company.id])],
        )

        project = self.env["project.project"].create(
            {
                "user_id": manager.id,
                "name": f"Procurement Project {code}",
                "is_ngo_project": True,
                "ngo_code": code,
                "company_id": company.id,
                "date_start": "2026-01-01",
                "date": "2026-12-31",
                "ngo_budget_amount": 1000,
            }
        )

        allocation = self.env["ngo.project.grant.allocation"].create(
            {
                "grant_id": grant.id,
                "project_id": project.id,
                "amount": 500,
                "date_start": "2026-02-01",
                "date_end": "2026-11-30",
            }
        )

        category = self.env["ngo.budget.category"].create(
            {
                "code": code.replace("-", "_").upper(),
                "name": f"Procurement Category {code}",
                "description": "Procurement integration test category",
                "company_id": company.id,
            }
        )

        assert grant.currency_id, "Grant currency is missing"
        assert allocation.currency_id, "Allocation currency is missing"
        assert allocation.currency_id == company.currency_id, (
            "Allocation and company currencies differ"
        )

        return self.env["ngo.budget.line"].create(
            {
                "allocation_id": allocation.id,
                "category_id": category.id,
                "amount": 500,
            }
        )

    def _purchase_line(self, company=None, price=100):
        """Create a draft PO with one accountable purchase line."""
        company = company or self.env.company

        vendor = self.env["res.partner"].create(
            {
                "name": "Procurement Lifecycle Vendor",
            }
        )
        product = self.env["product.product"].create(
            {
                "name": "Procurement Lifecycle Product",
                "purchase_ok": True,
            }
        )
        order = self.env["purchase.order"].create(
            {
                "partner_id": vendor.id,
                "company_id": company.id,
            }
        )
        line = self.env["purchase.order.line"].create(
            {
                "order_id": order.id,
                "product_id": product.id,
                "name": "Procurement Lifecycle Item",
                "product_qty": 1,
                "uom_id": self.env.ref("uom.product_uom_unit").id,
                "price_unit": price,
                "date_planned": "2026-11-25 09:00:00",
            }
        )
        return order, line
