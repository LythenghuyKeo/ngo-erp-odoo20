"""Expense request model for NGO budget tracking."""

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from ..domain.expense_rules import validate_expense_amount, validate_expense_date


class ExpenseRequest(models.Model):
    _name = "ngo.expense.request"
    _description = "Expense Request"
    _order = "expense_date DESC, create_date DESC"

    IMMUTABLE = frozenset({"grant_id", "project_id", "company_id", "currency_id", "state"})
    DERIVED = frozenset({"company_id", "currency_id"})

    requester_id = fields.Many2one(
        "res.users",
        required=True,
        readonly=True,
        default=lambda self: self.env.user,
        copy=False,
        index=True,
        string="Requester",
    )
    grant_id = fields.Many2one(
        "ngo.grant",
        required=True,
        ondelete="restrict",
        index=True,
        string="Grant",
    )
    project_id = fields.Many2one(
        "project.project",
        ondelete="restrict",
        index=True,
        string="Project",
    )
    company_id = fields.Many2one(
        "res.company",
        related="grant_id.company_id",
        store=True,
        readonly=True,
    )
    currency_id = fields.Many2one(
        "res.currency",
        related="grant_id.currency_id",
        store=True,
        readonly=True,
    )
    category_id = fields.Many2one(
        "ngo.budget.category",
        required=True,
        ondelete="restrict",
        index=True,
        string="Budget Category",
    )
    amount = fields.Monetary(required=True, string="Amount")
    expense_date = fields.Date(required=True, string="Expense Date")
    description = fields.Text(required=True, string="Description")
    state = fields.Selection(
        [("draft", "Draft"), ("submitted", "Submitted")],
        required=True,
        readonly=True,
        copy=False,
        default="draft",
    )

    @api.depends("grant_id", "expense_date")
    def _compute_display_name(self):
        for record in self:
            grant_name = record.grant_id.name if record.grant_id else "?"
            date_str = record.expense_date.strftime("%Y-%m-%d") if record.expense_date else "?"
            record.display_name = f"{grant_name} ({date_str})"

    @api.model_create_multi
    def create(self, vals_list):
        prepared = []
        for vals in vals_list:
            required_fields = ("grant_id", "category_id", "expense_date", "description", "amount")
            values = self.default_get([name for name in required_fields if name not in vals])
            values.update(vals)
            if values.get("requester_id", self.env.uid) != self.env.uid:
                raise AccessError(_("Expense requests are always filed by the current user."))
            if self.DERIVED.intersection(values):
                raise AccessError(_("Company and currency come from the grant."))
            if values.get("state", "draft") != "draft":
                raise UserError(_("Expense requests start as drafts."))
            for field_name in ("grant_id", "category_id", "expense_date", "description"):
                if not values.get(field_name):
                    raise ValidationError(_("Expense field %s is required.", field_name))
            values["state"] = "draft"
            values["requester_id"] = self.env.uid
            self._check_amount_value(values.get("amount"))
            prepared.append(values)
        self._lock_funding(prepared)
        requests = super().create(prepared)
        requests._validate_links(check_category_active=True)
        return requests

    def _lock_funding(self, vals_list):
        """Lock funding policy rows to serialize with grant/allocation mutations.

        Same protocol as NGO-11: concurrent close, cancel, return or grant identity
        edits will serialize and either wait or fail their repeatable-read check.
        """
        grant_ids = {v["grant_id"] for v in vals_list if v.get("grant_id")}
        project_ids = {v["project_id"] for v in vals_list if v.get("project_id")}
        if grant_ids or project_ids:
            allocations = self.env["ngo.funding.policy"]._allocations(grant_ids, project_ids)
            self.env["ngo.funding.policy"]._lock(grant_ids, project_ids, allocations.ids)

    def write(self, vals):
        if "requester_id" in vals:
            raise AccessError(_("The requester cannot be changed."))
        if self.IMMUTABLE.intersection(vals):
            raise UserError(_("Grant, project, company, currency and state cannot be changed."))
        if any(request.state != "draft" for request in self):
            raise UserError(_("Only draft expense requests can be edited."))
        if "amount" in vals:
            self._check_amount_value(vals["amount"])
        result = super().write(vals)
        self._validate_links(check_category_active="category_id" in vals)
        return result

    def action_submit(self):
        """Validate the entire batch before entering the approval workflow."""
        if not self.env.user.has_group("ngo_expenses.group_expense_requester"):
            raise AccessError(_("Only Expense Requesters can submit expenses."))
        self.check_access("write")
        if any(request.requester_id != self.env.user for request in self):
            raise AccessError(_("Only the original requester can submit an expense."))
        with self.env.cr.savepoint():
            self._lock_funding(
                [{"grant_id": r.grant_id.id, "project_id": r.project_id.id} for r in self]
            )
            # Serialize category selection against archival; only locks, no business SQL writes.
            categories = self.category_id
            categories.flush_recordset()
            if categories:
                self.env.cr.execute(
                    "SELECT id FROM ngo_budget_category WHERE id = ANY(%s) ORDER BY id FOR UPDATE",
                    [sorted(categories.ids)],
                )
                categories.invalidate_recordset()
            for request in self:
                if request.state != "draft":
                    raise UserError(_("Only draft expense requests can be submitted."))
                if not (request.description or "").strip():
                    raise ValidationError(_("An expense description is required."))
                if not request.grant_id or not request.category_id or not request.expense_date:
                    raise ValidationError(_("Grant, category and expense date are required."))
                project = request.project_id
                if project and (
                    not project.active
                    or not project.is_ngo_project
                    or project.company_id != request.company_id
                ):
                    raise ValidationError(
                        _("Submission requires an unarchived NGO project in the grant company.")
                    )
                if project:
                    try:
                        validate_expense_date(
                            request.expense_date, project.date_start, project.date
                        )
                    except ValueError as exc:
                        raise ValidationError(str(exc)) from exc
            self._validate_links(check_category_active=True)
            # Bypass only the public write guard; normal ORM access checks remain active.
            return super().write({"state": "submitted"})

    @api.ondelete(at_uninstall=False)
    def _unlink_only_draft(self):
        if any(request.state != "draft" for request in self):
            raise UserError(_("Only draft expense requests can be deleted."))

    def _check_amount_value(self, amount):
        """Validate amount before Monetary field conversion.

        Rejects bool, non-number, NaN, infinity, zero and negatives.
        """
        try:
            validate_expense_amount(amount)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

    def _validate_links(self, check_category_active):
        """Validate grant, project, category and date relationships."""
        Allocation = self.env["ngo.project.grant.allocation"]
        for request in self:
            grant, project, category = request.grant_id, request.project_id, request.category_id

            if grant.state != "active":
                raise ValidationError(_("Expenses can only be requested on active grants."))
            if not grant.company_id:
                raise ValidationError(_("The grant has no assigned company."))
            if category.company_id != grant.company_id:
                raise ValidationError(_("The budget category must belong to the grant's company."))
            if check_category_active and not category.active:
                raise ValidationError(_("Archived budget categories cannot be used."))

            period = (grant.start_date, grant.end_date)
            if project:
                allocation = Allocation.search(
                    [
                        ("grant_id", "=", grant.id),
                        ("project_id", "=", project.id),
                        ("state", "=", "approved"),
                    ],
                    limit=1,
                )
                if not allocation:
                    raise ValidationError(
                        _("The grant does not fund this project (no approved allocation).")
                    )
                period = (allocation.date_start, allocation.date_end)

            try:
                validate_expense_amount(request.amount)
                validate_expense_date(request.expense_date, *period)
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc

            if request.currency_id.compare_amounts(request.amount, 0) <= 0:
                raise ValidationError(_("Expense amount must be positive at currency precision."))
