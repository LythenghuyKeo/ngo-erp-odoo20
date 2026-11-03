"""Use committed disposable fixtures and independent real DB transactions."""

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from odoo import SUPERUSER_ID, api
from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import DummyRLock, TransactionCase, new_test_user
from psycopg2.errors import SerializationFailure

from ..models.allocation import ProjectGrantAllocation


@tagged("post_install", "-at_install")
class TestFundingConcurrency(TransactionCase):
    def _race(self, shared_project=False, reduction=False):
        registry = self.registry
        token = uuid.uuid4().hex[:10]
        projects, grants, rows, user = [], [], [], None
        company_id = self.env.company.id
        try:
            with registry._db.cursor() as cr:
                env = api.Environment(cr, SUPERUSER_ID, {"allowed_company_ids": [company_id]})
                user = new_test_user(
                    env,
                    login=f"funding_race_{token}",
                    groups="ngo_projects.group_funding_approver",
                    context={"no_reset_password": True},
                ).id
                donor = env["res.partner"].create({"name": f"Race Donor {token}"})
                donor_id = donor.id
                for index in range(1 if shared_project else 2):
                    project = env["project.project"].create(
                        {
                            "name": f"Race {token} {index}",
                            "is_ngo_project": True,
                            "ngo_code": f"RACE-{token}-{index}",
                            "company_id": company_id,
                            "user_id": user,
                            "ngo_budget_amount": 100,
                            "description": "Concurrency fixture",
                            "date_start": "2026-01-01",
                            "date": "2026-12-31",
                        }
                    )
                    projects.append(project.id)
                for index in range(2 if shared_project else 1):
                    grant = env["ngo.grant"].create(
                        {
                            "name": f"Race Grant {token} {index}",
                            "donor_id": donor_id,
                            "amount": 100,
                            "company_id": company_id,
                            "currency_id": env.company.currency_id.id,
                            "start_date": "2026-01-01",
                            "end_date": "2026-12-31",
                        }
                    )
                    grant.with_user(user).action_activate()
                    grants.append(grant.id)
                for index in range(1 if reduction else 2):
                    row = env["ngo.project.grant.allocation"].create(
                        {
                            "project_id": projects[0 if shared_project else index],
                            "grant_id": grants[index if shared_project else 0],
                            "amount": 60,
                            "date_start": "2026-01-01",
                            "date_end": "2026-12-31",
                        }
                    )
                    rows.append(row.id)
                cr.commit()

            barrier = threading.Barrier(2, timeout=20)

            def worker(index):
                serialized = False
                for attempt in range(2):
                    try:
                        with registry._db.cursor() as cr:
                            env = api.Environment(cr, user, {"allowed_company_ids": [company_id]})
                            if reduction and index == 1:
                                record = env["ngo.grant"].browse(grants[0])
                                record.read(["amount"])
                            else:
                                record = env["ngo.project.grant.allocation"].browse(rows[index])
                                record.read(["state"])
                            if attempt == 0:
                                barrier.wait()
                            if reduction and index == 1:
                                record.write({"amount": 50})
                            else:
                                record.action_approve()
                            cr.commit()
                            return "accepted", serialized
                    except SerializationFailure:
                        serialized = True
                    except ValidationError:
                        return "capacity_rejected", serialized
                raise AssertionError("Unexpected repeated serialization failure")

            with (
                patch.object(type(registry), "_lock", DummyRLock()),
                ThreadPoolExecutor(max_workers=2) as executor,
            ):
                futures = [executor.submit(worker, index) for index in range(2)]
                results = [future.result(timeout=40) for future in futures]
            self.assertEqual(
                sorted(result[0] for result in results), ["accepted", "capacity_rejected"]
            )
            self.assertTrue(
                any(result[1] for result in results),
                "The stale transaction must serialize before retry",
            )
            with registry._db.cursor() as cr:
                env = api.Environment(cr, SUPERUSER_ID, {})
                for grant in env["ngo.grant"].browse(grants):
                    approved = env["ngo.project.grant.allocation"].search(
                        [("grant_id", "=", grant.id), ("state", "=", "approved")]
                    )
                    self.assertLessEqual(sum(approved.mapped("amount")), grant.amount)
                for project in env["project.project"].browse(projects):
                    approved = env["ngo.project.grant.allocation"].search(
                        [("project_id", "=", project.id), ("state", "=", "approved")]
                    )
                    self.assertLessEqual(sum(approved.mapped("amount")), project.ngo_budget_amount)
        finally:
            # These committed records exist only in the disposable test DB.
            # Skip the feature's retention guard, while keeping mail cleanup.
            with registry._db.cursor() as cr:
                env = api.Environment(cr, SUPERUSER_ID, {})
                if rows:
                    super(
                        ProjectGrantAllocation,
                        env["ngo.project.grant.allocation"].browse(rows).exists(),
                    ).unlink()
                env["project.project"].browse(projects).exists().unlink()
                env["ngo.grant"].browse(grants).exists().unlink()
                if user:
                    env["res.users"].browse(user).exists().unlink()
                if "donor_id" in locals():
                    env["res.partner"].browse(donor_id).exists().unlink()
                cr.commit()

    def test_two_approvals_share_grant_capacity(self):
        self._race()

    def test_two_approvals_share_project_capacity(self):
        self._race(shared_project=True)

    def test_grant_reduction_races_approval(self):
        self._race(reduction=True)
