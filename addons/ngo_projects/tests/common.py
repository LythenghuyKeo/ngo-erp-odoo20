"""Real-user fixtures shared by NGO registry and funding tests."""

from odoo.tests.common import TransactionCase, new_test_user


class FundingCase(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_a = cls.env.company
        cls.company_b = cls.env["res.company"].create(
            {"name": "NGO Test Company B", "currency_id": cls.company_a.currency_id.id}
        )
        roles = {
            "manager": "ngo_projects.group_ngo_project_manager",
            "other_manager": "ngo_projects.group_ngo_project_manager",
            "manager_b": "ngo_projects.group_ngo_project_manager",
            "viewer": "ngo_projects.group_ngo_project_viewer",
            "approver": "ngo_projects.group_funding_approver",
            "preparer_approver": (
                "ngo_projects.group_ngo_project_manager,ngo_projects.group_funding_approver"
            ),
            "grant_manager": "ngo_grants.group_grant_approver,base.group_partner_manager",
            "native_admin": "project.group_project_manager,base.group_allow_export",
            "employee": "base.group_user,base.group_allow_export",
        }
        for name, groups in roles.items():
            companies = cls.company_b if name == "manager_b" else cls.company_a
            if name in {"grant_manager", "preparer_approver"}:
                companies = cls.company_a | cls.company_b
            setattr(
                cls,
                name,
                new_test_user(
                    cls.env,
                    login=f"ngo11_{name}",
                    groups=groups,
                    company_id=companies[0].id,
                    company_ids=[(6, 0, companies.ids)],
                ),
            )
        cls.portal = new_test_user(
            cls.env,
            login="ngo11_portal",
            groups="base.group_portal",
            company_id=cls.company_a.id,
            company_ids=[(6, 0, [cls.company_a.id])],
        )
        cls.donor = cls.env["res.partner"].create(
            {"name": "NGO Funding Test Donor", "is_donor": True, "company_id": False}
        )

    def _model(self, model, user, company=None):
        company = company or user.company_id
        return self.env[model].with_user(user).with_context(allowed_company_ids=[company.id])

    def _grant(self, amount=1000, company=None, active=True, **overrides):
        company = company or self.company_a
        values = {
            "name": "NGO Funding Test Grant",
            "donor_id": self.donor.id,
            "amount": amount,
            "company_id": company.id,
            "currency_id": company.currency_id.id,
            "agreement_reference": "NGO11-AWARD",
            "start_date": "2026-01-01",
            "end_date": "2026-12-31",
            **overrides,
        }
        grant = self._model("ngo.grant", self.grant_manager, company).create(values)
        if active:
            grant.action_submit()
            grant.action_approve()
        return grant

    def _project(self, code="NGO11-ONE", budget=1000, company=None, manager=None, **overrides):
        company = company or self.company_a
        manager = manager or (self.manager_b if company == self.company_b else self.manager)
        return self._model("project.project", manager, company).create(
            {
                "name": "NGO Funding Test Project",
                "is_ngo_project": True,
                "ngo_code": code,
                "company_id": company.id,
                "user_id": manager.id,
                "date_start": "2026-01-01",
                "date": "2026-12-31",
                "ngo_budget_amount": budget,
                **overrides,
            }
        )

    def _allocation(self, grant=None, project=None, amount=100, user=None, **overrides):
        project = project or self._project()
        grant = grant or self._grant()
        user = user or project.user_id
        return self._model("ngo.project.grant.allocation", user, project.company_id).create(
            {
                "grant_id": grant.id,
                "project_id": project.id,
                "amount": amount,
                "date_start": "2026-02-01",
                "date_end": "2026-11-30",
                **overrides,
            }
        )

    def _as_approver(self, allocation):
        return allocation.with_user(self.approver).with_context(
            allowed_company_ids=[self.company_a.id]
        )

    def _snapshot(self, allocation):
        return allocation.read(
            [
                "grant_id",
                "project_id",
                "amount",
                "state",
                "ever_approved",
                "approved_by",
                "approved_on",
                "date_start",
                "date_end",
                "decision_reason",
            ]
        )
