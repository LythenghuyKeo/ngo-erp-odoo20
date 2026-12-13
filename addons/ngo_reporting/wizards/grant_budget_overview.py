from odoo import Command, fields, models


class GrantBudgetOverviewWizard(models.TransientModel):
    _name = "ngo.grant.budget.overview.wizard"
    _description = "Grant Budget Overview"

    company_id = fields.Many2one(
        "res.company",
        string="Company",
        default=lambda self: self.env.company,
        readonly=True,
    )
    snapshot_date = fields.Date(
        string="Snapshot Date",
        default=fields.Date.context_today,
        readonly=True,
        help="Current data snapshot. Historical balances are not available.",
    )
    grant_ids = fields.Many2many(
        "ngo.grant",
        string="Grants",
        domain="[('company_id', '=', company_id)]",
    )
    project_ids = fields.Many2many(
        "project.project",
        string="Projects",
        domain="[('company_id', '=', company_id), ('is_ngo_project', '=', True)]",
    )
    category_ids = fields.Many2many(
        "ngo.budget.category",
        string="Budget Categories",
        domain="[('company_id', '=', company_id)]",
    )
    line_ids = fields.One2many(
        "ngo.grant.budget.overview.line",
        "wizard_id",
        string="Budget Lines",
        readonly=True,
    )
    total_ids = fields.One2many(
        "ngo.grant.budget.overview.currency.total",
        "wizard_id",
        string="Totals by Currency",
        readonly=True,
    )
    has_refreshed = fields.Boolean(readonly=True)
    has_results = fields.Boolean(readonly=True)

    def action_refresh(self):
        self.ensure_one()
        result = self.env["ngo.budget.availability"].get_availability(
            grant_ids=self.grant_ids.ids,
            project_ids=self.project_ids.ids,
            category_ids=self.category_ids.ids,
        )
        budget_lines = self.env["ngo.budget.line"].browse(list(result["lines"]))
        line_commands = [
            Command.create(
                {
                    "budget_line_id": budget_line.id,
                    "grant_id": budget_line.grant_id.id,
                    "project_id": budget_line.project_id.id,
                    "category_id": budget_line.category_id.id,
                    "currency_id": budget_line.currency_id.id,
                    "budget": result["lines"][budget_line.id]["budget"],
                    "open_commitments": result["lines"][budget_line.id]["open"],
                    "posted_actuals": result["lines"][budget_line.id]["actual"],
                    "available_balance": result["lines"][budget_line.id]["available"],
                }
            )
            for budget_line in budget_lines
        ]
        total_commands = [
            Command.create(
                {
                    "currency_id": currency_id,
                    "budget": amounts["budget"],
                    "open_commitments": amounts["open"],
                    "posted_actuals": amounts["actual"],
                    "available_balance": amounts["available"],
                }
            )
            for currency_id, amounts in result["totals"].items()
        ]
        self.write(
            {
                "company_id": self.env.company.id,
                "snapshot_date": fields.Date.context_today(self),
                "line_ids": [Command.clear(), *line_commands],
                "total_ids": [Command.clear(), *total_commands],
                "has_refreshed": True,
                "has_results": bool(result["lines"]),
            }
        )
        return True

    def action_clear_filters(self):
        self.ensure_one()
        self.write(
            {
                "company_id": self.env.company.id,
                "snapshot_date": fields.Date.context_today(self),
                "grant_ids": [Command.clear()],
                "project_ids": [Command.clear()],
                "category_ids": [Command.clear()],
                "line_ids": [Command.clear()],
                "total_ids": [Command.clear()],
                "has_refreshed": False,
                "has_results": False,
            }
        )
        return True


class GrantBudgetOverviewLine(models.TransientModel):
    _name = "ngo.grant.budget.overview.line"
    _description = "Grant Budget Overview Line"
    _order = "grant_id, project_id, category_id"

    wizard_id = fields.Many2one(
        "ngo.grant.budget.overview.wizard",
        required=True,
        ondelete="cascade",
    )
    budget_line_id = fields.Many2one("ngo.budget.line", readonly=True)
    grant_id = fields.Many2one("ngo.grant", readonly=True)
    project_id = fields.Many2one("project.project", readonly=True)
    category_id = fields.Many2one("ngo.budget.category", readonly=True)
    currency_id = fields.Many2one("res.currency", readonly=True)
    budget = fields.Monetary(string="Approved Budget", currency_field="currency_id", readonly=True)
    open_commitments = fields.Monetary(
        string="Open Commitments and Reservations",
        currency_field="currency_id",
        readonly=True,
    )
    posted_actuals = fields.Monetary(
        string="Posted Actuals",
        currency_field="currency_id",
        readonly=True,
    )
    available_balance = fields.Monetary(
        string="Available Balance",
        currency_field="currency_id",
        readonly=True,
    )


class GrantBudgetOverviewCurrencyTotal(models.TransientModel):
    _name = "ngo.grant.budget.overview.currency.total"
    _description = "Grant Budget Overview Total by Currency"
    _order = "currency_id"

    wizard_id = fields.Many2one(
        "ngo.grant.budget.overview.wizard",
        required=True,
        ondelete="cascade",
    )
    currency_id = fields.Many2one("res.currency", readonly=True)
    budget = fields.Monetary(string="Approved Budget", currency_field="currency_id", readonly=True)
    open_commitments = fields.Monetary(
        string="Open Commitments and Reservations",
        currency_field="currency_id",
        readonly=True,
    )
    posted_actuals = fields.Monetary(
        string="Posted Actuals",
        currency_field="currency_id",
        readonly=True,
    )
    available_balance = fields.Monetary(
        string="Available Balance",
        currency_field="currency_id",
        readonly=True,
    )
