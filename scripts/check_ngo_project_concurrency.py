"""Check NGO funding races with independent disposable database transactions.

Pipe to Odoo shell after installing NGO Grants + NGO Projects. Fixtures are
committed solely so separate worker cursors can see them. Never use a persistent
application database; no business-model method commits a transaction.
"""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4


def main(env):
    from odoo import api
    from odoo.exceptions import AccessError, UserError, ValidationError
    from odoo.tests.common import new_test_user
    from psycopg2 import Error as DatabaseError

    if not env.cr.dbname.startswith("ngo_test_"):
        raise RuntimeError("Use an explicitly disposable ngo_test_* database")
    token = uuid4().hex[:10]
    company_id = env.company.id
    manager = new_test_user(
        env, login=f"race11_manager_{token}", groups="ngo_projects.group_ngo_project_manager"
    )
    approver = new_test_user(
        env, login=f"race11_approver_{token}", groups="ngo_projects.group_funding_approver"
    )
    grant_manager = new_test_user(
        env,
        login=f"race11_grant_{token}",
        groups="ngo_grants.group_grant_approver,base.group_partner_manager",
    )
    donor = env["res.partner"].create({"name": "NGO11 Race Donor", "is_donor": True})

    def grant():
        row = (
            env["ngo.grant"]
            .with_user(grant_manager)
            .create(
                {
                    "name": "NGO11 Race Award",
                    "company_id": company_id,
                    "donor_id": donor.id,
                    "amount": 100,
                    "agreement_reference": "NGO11-RACE",
                    "start_date": "2026-01-01",
                    "end_date": "2026-12-31",
                }
            )
        )
        row.action_submit()
        row.action_approve()
        return row

    sequence = 0

    def project():
        nonlocal sequence
        sequence += 1
        return (
            env["project.project"]
            .with_user(manager)
            .create(
                {
                    "name": "NGO11 Race Project",
                    "is_ngo_project": True,
                    "ngo_code": f"RACE-{token}-{sequence}",
                    "user_id": manager.id,
                    "company_id": company_id,
                    "ngo_budget_amount": 100,
                    "date_start": "2026-01-01",
                    "date": "2026-12-31",
                }
            )
        )

    def allocation(award, registry_project):
        return (
            env["ngo.project.grant.allocation"]
            .with_user(manager)
            .create(
                {
                    "grant_id": award.id,
                    "project_id": registry_project.id,
                    "amount": 80,
                    "date_start": "2026-02-01",
                    "date_end": "2026-11-30",
                }
            )
        )

    registry = env.registry

    def request(operation, target, user_id, barrier=None):
        with registry.cursor() as cr:
            try:
                cr.execute("SET LOCAL lock_timeout = '15s'")
                cr.execute("SET LOCAL statement_timeout = '30s'")
                context = {"allowed_company_ids": [company_id]}
                if isinstance(target, dict):
                    context["allowed_company_ids"] = target.get("allowed_company_ids", [company_id])
                worker_env = api.Environment(cr, user_id, context)
                if operation in {"approve", "reduce"}:
                    row = worker_env["ngo.project.grant.allocation"].browse(target)
                    row.read(["state", "amount"])
                    row.grant_id.read(["amount", "state"])
                    row.project_id.read(["ngo_budget_amount"])
                elif operation == "create_first_allocation":
                    worker_env["ngo.grant"].browse(target["grant_id"]).read(
                        ["company_id", "currency_id"]
                    )
                    worker_env["project.project"].browse(target["project_id"]).read(
                        ["company_id", "currency_id"]
                    )
                elif operation == "change_company_currency":
                    worker_env["res.company"].browse(target["company_id"]).read(["currency_id"])
                elif operation in {"create_first_grant", "change_donor_company"}:
                    worker_env["res.partner"].browse(target["donor_id"]).read(["company_id"])
                elif operation in {
                    "create_first_project",
                    "create_first_project_defaults",
                    "change_analytic_company",
                }:
                    worker_env["account.analytic.account"].browse(target["account_id"]).read(
                        ["company_id"]
                    )
                elif operation in {"convert_analytic_project", "convert_customer_project"}:
                    worker_env["project.project"].browse(target["project_id"]).read(
                        ["name", "company_id", "account_id", "partner_id"]
                    )
                else:
                    raise RuntimeError(f"Unknown race operation: {operation}")
                # Source reads pin both repeatable-read snapshots before mutation,
                # including races where no linked child exists yet.
                if barrier is not None:
                    barrier.wait(timeout=15)
                if operation == "approve":
                    row.action_approve()
                elif operation == "reduce":
                    row.project_id.write({"ngo_budget_amount": 50})
                elif operation == "create_first_allocation":
                    worker_env["ngo.project.grant.allocation"].create(
                        {
                            "grant_id": target["grant_id"],
                            "project_id": target["project_id"],
                            "amount": 10,
                            "date_start": "2026-02-01",
                            "date_end": "2026-11-30",
                        }
                    )
                elif operation == "change_company_currency":
                    worker_env["res.company"].browse(target["company_id"]).write(
                        {
                            "currency_id": target["new_currency_id"],
                        }
                    )
                elif operation == "create_first_grant":
                    worker_env["ngo.grant"].create(
                        {
                            "name": "NGO11 First Grant Race",
                            "donor_id": target["donor_id"],
                            "company_id": company_id,
                            "amount": 100,
                        }
                    )
                elif operation == "change_donor_company":
                    worker_env["res.partner"].browse(target["donor_id"]).write(
                        {
                            "company_id": target["new_company_id"],
                        }
                    )
                elif operation in {"create_first_project", "create_first_project_defaults"}:
                    model = worker_env["project.project"]
                    values = {
                        "name": "NGO11 First Project Race",
                        "is_ngo_project": True,
                        "ngo_code": target["code"],
                        "user_id": user_id,
                        "company_id": company_id,
                    }
                    if operation == "create_first_project_defaults":
                        model = model.with_context(default_account_id=target["account_id"])
                    else:
                        values["account_id"] = target["account_id"]
                    model.create(values)
                elif operation in {"convert_analytic_project", "convert_customer_project"}:
                    worker_env["project.project"].browse(target["project_id"]).write(
                        {
                            "is_ngo_project": True,
                            "ngo_code": target["code"],
                        }
                    )
                elif operation == "change_analytic_company":
                    worker_env["account.analytic.account"].browse(target["account_id"]).write(
                        {
                            "company_id": target["new_company_id"],
                        }
                    )
                worker_env.flush_all()
                cr.commit()
                return "committed"
            except DatabaseError as exc:
                cr.rollback()
                if exc.pgcode == "40001":
                    return "serialization_retry"
                raise
            except (AccessError, UserError, ValidationError):
                cr.rollback()
                return "rejected"

    def race(operations):
        barrier = Barrier(2)
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(request, operation, row_id, user_id, barrier)
                for operation, row_id, user_id in operations
            ]
            outcomes = [future.result(timeout=60) for future in futures]
        # Native company/access constraints can reject the losing request directly
        # before PostgreSQL reports a serialization conflict. Both preserve the
        # invariant; still require exactly one commit and a rejected fresh retry.
        assert outcomes.count("committed") == 1, outcomes
        loser = next(index for index, outcome in enumerate(outcomes) if outcome != "committed")
        assert outcomes[loser] in {"serialization_retry", "rejected"}, outcomes
        assert request(*operations[loser]) == "rejected", (
            "Fresh request bypassed funding capacity or source-identity validation"
        )
        # The shell's original cursor may already hold a repeatable-read snapshot
        # from fixture/registry work. Cache invalidation alone cannot refresh that
        # snapshot. Observe worker commits from a fresh validation transaction.
        env.cr.rollback()
        env.invalidate_all()
        print(
            "NGO11_RACE_REQUESTS_OK: "
            + "/".join(item[0] for item in operations)
            + f"; one commit, loser {outcomes[loser]}, fresh retry rejected"
        )

    shared_grant = grant()
    first = allocation(shared_grant, project())
    second = allocation(shared_grant, project())
    grant_case = [("approve", first.id, approver.id), ("approve", second.id, approver.id)]
    shared_project = project()
    third = allocation(grant(), shared_project)
    fourth = allocation(grant(), shared_project)
    project_case = [("approve", third.id, approver.id), ("approve", fourth.id, approver.id)]
    reduction_project = project()
    fifth = allocation(grant(), reduction_project)
    reduction_case = [("approve", fifth.id, approver.id), ("reduce", fifth.id, manager.id)]
    # First-link races need untouched source identities; existing links would make
    # the source mutation fail before reaching the concurrency boundary.
    alternate_currency = env.ref("base.EUR")
    if alternate_currency == env.company.currency_id:
        alternate_currency = env.ref("base.USD")
    alternate_currency.active = True
    source_company = env["res.company"].create(
        {
            "name": f"NGO11 Source Race {token}",
            "currency_id": env.company.currency_id.id,
        }
    )
    source_manager = new_test_user(
        env,
        login=f"race11_source_manager_{token}",
        groups="ngo_projects.group_ngo_project_manager",
        company_id=source_company.id,
        company_ids=[(6, 0, source_company.ids)],
    )
    source_grant_manager = new_test_user(
        env,
        login=f"race11_source_grant_{token}",
        groups="ngo_grants.group_grant_approver",
        company_id=source_company.id,
        company_ids=[(6, 0, source_company.ids)],
    )
    source_admin = new_test_user(
        env,
        login=f"race11_source_admin_{token}",
        groups="base.group_system",
        company_id=source_company.id,
        company_ids=[(6, 0, source_company.ids)],
    )
    source_grant = (
        env["ngo.grant"]
        .with_user(source_grant_manager)
        .with_context(
            allowed_company_ids=source_company.ids,
        )
        .create(
            {
                "name": "NGO11 First Allocation Award",
                "donor_id": donor.id,
                "amount": 100,
                "company_id": source_company.id,
                "currency_id": source_company.currency_id.id,
            }
        )
    )
    source_project = (
        env["project.project"]
        .with_user(source_manager)
        .with_context(
            allowed_company_ids=source_company.ids,
        )
        .create(
            {
                "name": "NGO11 First Allocation Project",
                "is_ngo_project": True,
                "ngo_code": f"SOURCE-{token}",
                "company_id": source_company.id,
                "user_id": source_manager.id,
                "date_start": "2026-01-01",
                "date": "2026-12-31",
            }
        )
    )
    # Dates are needed for a draft association but the grant need not be active.
    source_grant.write({"start_date": "2026-01-01", "end_date": "2026-12-31"})
    first_link_case = [
        (
            "create_first_allocation",
            {
                "grant_id": source_grant.id,
                "project_id": source_project.id,
                "allowed_company_ids": source_company.ids,
            },
            source_manager.id,
        ),
        (
            "change_company_currency",
            {
                "company_id": source_company.id,
                "new_currency_id": alternate_currency.id,
                "allowed_company_ids": source_company.ids,
            },
            source_admin.id,
        ),
    ]
    other_company = env["res.company"].create(
        {
            "name": f"NGO11 Other Source Company {token}",
            "currency_id": env.company.currency_id.id,
        }
    )
    source_contact_manager = new_test_user(
        env,
        login=f"race11_contact_{token}",
        groups="ngo_grants.group_grant_manager,base.group_partner_manager",
        company_id=company_id,
        company_ids=[(6, 0, [company_id, other_company.id])],
    )
    source_donor = env["res.partner"].create(
        {
            "name": "NGO11 First Grant Donor",
            "is_donor": True,
            "company_id": False,
        }
    )
    donor_case = [
        ("create_first_grant", {"donor_id": source_donor.id}, source_contact_manager.id),
        (
            "change_donor_company",
            {
                "donor_id": source_donor.id,
                "new_company_id": other_company.id,
                "allowed_company_ids": [company_id, other_company.id],
            },
            source_contact_manager.id,
        ),
    ]
    plan = env["account.analytic.plan"].create({"name": "NGO11 Source Race Analytic Plan"})
    shared_account = env["account.analytic.account"].create(
        {
            "name": "NGO11 First Project Account",
            "plan_id": plan.id,
            "company_id": False,
        }
    )
    analytic_manager = new_test_user(
        env,
        login=f"race11_analytic_{token}",
        groups="project.group_project_manager",
        company_id=company_id,
        company_ids=[(6, 0, [company_id, other_company.id])],
    )
    analytic_case = [
        (
            "create_first_project",
            {"account_id": shared_account.id, "code": f"ACCOUNT-{token}"},
            manager.id,
        ),
        (
            "change_analytic_company",
            {
                "account_id": shared_account.id,
                "new_company_id": other_company.id,
                "allowed_company_ids": [company_id, other_company.id],
            },
            analytic_manager.id,
        ),
    ]
    default_account = env["account.analytic.account"].create(
        {
            "name": "NGO11 First Default Project Account",
            "plan_id": plan.id,
            "company_id": False,
        }
    )
    default_account_case = [
        (
            "create_first_project_defaults",
            {"account_id": default_account.id, "code": f"DEFAULT-ACCOUNT-{token}"},
            manager.id,
        ),
        (
            "change_analytic_company",
            {
                "account_id": default_account.id,
                "new_company_id": other_company.id,
                "allowed_company_ids": [company_id, other_company.id],
            },
            analytic_manager.id,
        ),
    ]
    conversion_manager = new_test_user(
        env,
        login=f"race11_conversion_{token}",
        groups="ngo_projects.group_ngo_project_manager,project.group_project_manager",
        company_id=company_id,
        company_ids=[(6, 0, [company_id])],
    )
    conversion_account = env["account.analytic.account"].create(
        {
            "name": "NGO11 Conversion Account",
            "plan_id": plan.id,
            "company_id": False,
        }
    )
    ordinary_analytic = env["project.project"].create(
        {
            "name": "NGO11 Ordinary Analytic Conversion",
            "company_id": company_id,
            "account_id": conversion_account.id,
            "user_id": conversion_manager.id,
        }
    )
    analytic_conversion_case = [
        (
            "convert_analytic_project",
            {"project_id": ordinary_analytic.id, "code": f"CONVERT-ACCOUNT-{token}"},
            conversion_manager.id,
        ),
        (
            "change_analytic_company",
            {
                "account_id": conversion_account.id,
                "new_company_id": other_company.id,
                "allowed_company_ids": [company_id, other_company.id],
            },
            analytic_manager.id,
        ),
    ]
    conversion_customer = env["res.partner"].create(
        {
            "name": "NGO11 Conversion Customer",
            "company_id": False,
        }
    )
    ordinary_customer = env["project.project"].create(
        {
            "name": "NGO11 Ordinary Customer Conversion",
            "company_id": company_id,
            "partner_id": conversion_customer.id,
            "user_id": conversion_manager.id,
        }
    )
    customer_conversion_case = [
        (
            "convert_customer_project",
            {"project_id": ordinary_customer.id, "code": f"CONVERT-CUSTOMER-{token}"},
            conversion_manager.id,
        ),
        (
            "change_donor_company",
            {
                "donor_id": conversion_customer.id,
                "new_company_id": other_company.id,
                "allowed_company_ids": [company_id, other_company.id],
            },
            source_contact_manager.id,
        ),
    ]
    env.flush_all()
    env.cr.commit()

    race(grant_case)
    allocated = env["ngo.grant"].browse(shared_grant.id).ngo_allocated_amount
    assert allocated == 80, ("shared grant committed total", allocated)
    assert (first | second).filtered(lambda row: row.state == "approved").mapped("amount") == [80]
    # Start the next main snapshot after previous verification reads.
    env.cr.rollback()
    race(project_case)
    assert shared_project.ngo_funded_amount == 80
    assert (third | fourth).filtered(lambda row: row.state == "approved").mapped("amount") == [80]
    env.cr.rollback()
    race(reduction_case)
    assert reduction_project.ngo_funded_amount <= reduction_project.ngo_budget_amount
    assert (fifth.state, reduction_project.ngo_budget_amount) in {
        ("approved", 100),
        ("draft", 50),
    }
    env.cr.rollback()
    race(first_link_case)
    source_rows = env["ngo.project.grant.allocation"].search(
        [("project_id", "=", source_project.id)]
    )
    if source_rows:
        assert len(source_rows) == 1
        assert source_rows.currency_id == source_company.currency_id == source_grant.currency_id
    else:
        assert source_company.currency_id == alternate_currency
    env.cr.rollback()
    race(donor_case)
    donor_grants = env["ngo.grant"].search([("donor_id", "=", source_donor.id)])
    assert not donor_grants or all(
        not source_donor.company_id or row.company_id == source_donor.company_id
        for row in donor_grants
    )
    env.cr.rollback()
    race(analytic_case)
    account_projects = env["project.project"].search(
        [
            ("is_ngo_project", "=", True),
            ("account_id", "=", shared_account.id),
        ]
    )
    assert not account_projects or all(
        not shared_account.company_id or row.company_id == shared_account.company_id
        for row in account_projects
    )
    env.cr.rollback()
    race(default_account_case)
    default_projects = env["project.project"].search(
        [
            ("is_ngo_project", "=", True),
            ("account_id", "=", default_account.id),
        ]
    )
    assert not default_projects or all(
        not default_account.company_id or row.company_id == default_account.company_id
        for row in default_projects
    )
    env.cr.rollback()
    race(analytic_conversion_case)
    if ordinary_analytic.is_ngo_project:
        assert ordinary_analytic.company_id.id == company_id
        assert (
            not conversion_account.company_id
            or conversion_account.company_id == ordinary_analytic.company_id
        )
    env.cr.rollback()
    race(customer_conversion_case)
    if ordinary_customer.is_ngo_project:
        assert ordinary_customer.company_id.id == company_id
        assert (
            not conversion_customer.company_id
            or conversion_customer.company_id == ordinary_customer.company_id
        )
    env.cr.rollback()
    print(
        "NGO11_CONCURRENCY_OK: capacity races and first allocation/grant/project identity races preserved invariants"
    )


if "env" in globals():
    main(globals()["env"])
elif __name__ == "__main__":
    raise SystemExit("Pipe this script to odoo shell against a disposable ngo_test_* database")
