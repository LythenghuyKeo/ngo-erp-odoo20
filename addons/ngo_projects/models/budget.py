"""Odoo ORM adapters for budget categories and lines."""

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from ..domain.budget_rules import (
    validate_budget_category_code,
    validate_budget_category_description,
    validate_budget_category_name,
    validate_budget_line_amount,
)
from .access import check_funding_approver

GRANT_MANAGER_GROUP = "ngo_grants.group_grant_manager"


class NgoBudgetCategory(models.Model):
    _name = "ngo.budget.category"
    _description = "NGO Budget Category"
    _order = "company_id, code"

    code = fields.Char(required=True)
    name = fields.Char(required=True)
    description = fields.Text(required=True)
    company_id = fields.Many2one(
        "res.company",
        required=True,
        default=lambda self: self.env.company,
        ondelete="restrict",
    )
    active = fields.Boolean(default=True)

    @api.constrains("code", "name", "description")
    def _check_category_fields(self):
        for category in self:
            try:
                validate_budget_category_code(category.code)
                validate_budget_category_name(category.name)
                validate_budget_category_description(category.description)
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            # Normalize code, name, description
            if "code" in vals:
                try:
                    vals["code"] = validate_budget_category_code(vals["code"])
                except ValueError as exc:
                    raise ValidationError(str(exc)) from exc

            if "name" in vals:
                try:
                    vals["name"] = validate_budget_category_name(vals["name"])
                except ValueError as exc:
                    raise ValidationError(str(exc)) from exc

            if "description" in vals:
                try:
                    vals["description"] = validate_budget_category_description(vals["description"])
                except ValueError as exc:
                    raise ValidationError(str(exc)) from exc

            # Ensure company_id is set and authorized
            company_id = vals.get("company_id", self.env.company.id)
            if company_id not in self.env.user.company_ids.ids:
                raise ValidationError(
                    self.env._(
                        "You cannot create a budget category in a company "
                        "you are not authorized to access."
                    )
                )
            vals["company_id"] = company_id

            # Check uniqueness of code within company (including archived)
            if "code" in vals:
                existing = self.env["ngo.budget.category"].search(
                    [
                        ("code", "=", vals["code"]),
                        ("company_id", "=", company_id),
                    ]
                )
                if existing:
                    raise ValidationError(
                        self.env._(
                            "A budget category with code '%(code)s' already exists in this company."
                        )
                        % {"code": vals["code"]}
                    )

        return super().create(vals_list)

    def write(self, vals):
        # Reject explicit writes to code or company_id
        if "code" in vals:
            raise UserError(self.env._("Budget category code cannot be changed after creation."))
        if "company_id" in vals:
            raise UserError(self.env._("Budget category company cannot be changed after creation."))

        # Normalize and validate other fields
        if "name" in vals:
            try:
                vals["name"] = validate_budget_category_name(vals["name"])
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc

        if "description" in vals:
            try:
                vals["description"] = validate_budget_category_description(vals["description"])
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc

        # Validate archive/restore authorization
        if "active" in vals:
            if not self.env.user.has_group(GRANT_MANAGER_GROUP):
                raise AccessError(
                    self.env._("Only Grant Managers can archive or restore budget categories.")
                )

        return super().write(vals)

    def unlink(self):
        raise UserError(self.env._("Budget categories cannot be deleted. Use archival instead."))

    def copy(self, default=None):
        raise UserError(
            self.env._("Budget categories cannot be duplicated. Create a new category instead.")
        )

    def action_archive(self):
        if not self.env.user.has_group(GRANT_MANAGER_GROUP):
            raise AccessError(self.env._("Only Grant Managers can archive budget categories."))
        return self.write({"active": False})

    def action_unarchive(self):
        if not self.env.user.has_group(GRANT_MANAGER_GROUP):
            raise AccessError(self.env._("Only Grant Managers can restore budget categories."))
        return self.write({"active": True})


class NgoBudgetLine(models.Model):
    _name = "ngo.budget.line"
    _description = "NGO Budget Line"
    _order = "allocation_id, category_id"

    allocation_id = fields.Many2one(
        "ngo.project.grant.allocation",
        required=True,
        ondelete="restrict",
        string="Allocation",
    )
    category_id = fields.Many2one(
        "ngo.budget.category",
        required=True,
        ondelete="restrict",
        string="Category",
        domain="[('company_id', '=', company_id), ('active', '=', True)]",
    )
    amount = fields.Monetary(required=True, currency_field="currency_id")
    currency_id = fields.Many2one(
        "res.currency",
        readonly=True,
        related="allocation_id.currency_id",
        store=True,
    )
    state = fields.Selection(
        [("draft", "Draft"), ("approved", "Approved"), ("closed", "Closed")],
        default="draft",
        required=True,
    )
    approved_by = fields.Many2one("res.users", readonly=True, copy=False, ondelete="restrict")
    approved_on = fields.Datetime(readonly=True, copy=False)
    original_amount = fields.Monetary(
        currency_field="currency_id",
        readonly=True,
        copy=False,
        help="Amount at approval. Later changes are recorded as budget adjustments.",
    )
    adjustment_row_ids = fields.One2many(
        "ngo.budget.adjustment.line",
        "budget_line_id",
        string="Adjustment History",
        domain=[("adjustment_id.state", "=", "approved")],
        readonly=True,
    )

    # Stored related fields from allocation for reporting and filtering
    grant_id = fields.Many2one(
        "ngo.grant",
        readonly=True,
        related="allocation_id.grant_id",
        store=True,
        string="Grant",
    )
    project_id = fields.Many2one(
        "project.project",
        readonly=True,
        related="allocation_id.project_id",
        store=True,
        string="Project",
    )
    company_id = fields.Many2one(
        "res.company",
        readonly=True,
        related="allocation_id.company_id",
        store=True,
        string="Company",
    )

    @api.constrains("amount")
    def _check_budget_line_amount(self):
        for line in self:
            try:
                validate_budget_line_amount(line.amount)
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc

    @api.constrains("allocation_id", "category_id")
    def _check_unique_allocation_category(self):
        """Ensure one budget line per allocation-category pair."""
        for line in self:
            existing = self.search(
                [
                    ("allocation_id", "=", line.allocation_id.id),
                    ("category_id", "=", line.category_id.id),
                    ("id", "!=", line.id),
                ]
            )
            if existing:
                raise ValidationError(
                    self.env._("A budget line already exists for this allocation and category.")
                )

    @api.model_create_multi
    def create(self, vals_list):
        self.check_access("create")
        defaults = self.default_get(["allocation_id", "category_id"])
        values_list = []
        for vals in vals_list:
            self._check_server_fields(vals, creating=True)
            values = {
                **defaults,
                **vals,
                "state": "draft",
                "approved_by": False,
                "approved_on": False,
            }
            allocation = self.env["ngo.project.grant.allocation"].browse(
                values.get("allocation_id")
            )
            category = self.env["ngo.budget.category"].browse(values.get("category_id"))
            allocation.check_access("read")
            category.check_access("read")
            if allocation and category and category.company_id != allocation.company_id:
                raise ValidationError(
                    self.env._("Budget category must belong to the same company as the allocation.")
                )
            values_list.append(values)

        allocations = self.env["ngo.project.grant.allocation"].browse(
            [values["allocation_id"] for values in values_list if values.get("allocation_id")]
        )
        allocations._lock()
        lines = super().create(values_list)
        self._check_allocation_ceiling(allocations)
        return lines

    def write(self, vals):
        self.check_access("write")
        self._check_server_fields(vals)
        if "allocation_id" in vals:
            raise UserError(self.env._("Budget line allocation cannot be changed after creation."))
        if "category_id" in vals:
            raise UserError(self.env._("Budget line category cannot be changed after creation."))
        if "amount" not in vals:
            return super().write(vals)

        allocations = self.allocation_id
        allocations._lock()
        self.invalidate_recordset(["state"])
        if any(line.state != "draft" for line in self):
            raise UserError(self.env._("Only draft budget lines can change amount."))
        result = super().write(vals)
        self._check_allocation_ceiling(allocations)
        return result

    def _check_server_fields(self, vals, *, creating=False):
        protected = {
            "approved_by",
            "approved_on",
            "original_amount",
            "adjustment_row_ids",
            "grant_id",
            "project_id",
            "company_id",
            "currency_id",
        }
        if protected.intersection(vals) or (
            "state" in vals and (not creating or vals["state"] != "draft")
        ):
            raise AccessError(
                self.env._("Budget line state and approval fields belong to the workflow.")
            )

    @api.model
    def _check_allocation_ceiling(self, allocations):
        if not allocations:
            return
        # sudo counts all siblings for integrity. This aggregate is never exposed to the caller.
        rows = self.sudo()._read_group(
            [("allocation_id", "in", allocations.ids)],
            groupby=["allocation_id"],
            aggregates=["amount:sum"],
        )
        totals = {allocation.id: amount for allocation, amount in rows}
        for allocation in allocations:
            total = totals.get(allocation.id, 0.0)
            if allocation.currency_id.compare_amounts(total, allocation.amount) > 0:
                raise ValidationError(
                    self.env._("Budget lines cannot exceed the allocation amount.")
                )

    def action_approve(self):
        check_funding_approver(self.env)
        self.check_access("write")
        allocations = self.allocation_id
        allocations.check_access("read")
        allocations._lock()
        self.invalidate_recordset(["state"])
        for line in self:
            if line.state != "draft":
                raise UserError(self.env._("Only draft budget lines can be approved."))
            if line.allocation_id.state != "approved":
                raise UserError(self.env._("The allocation must be approved first."))
        self._check_allocation_ceiling(allocations)
        approved_on = fields.Datetime.now()
        for line in self:
            super(NgoBudgetLine, line).write(
                {
                    "state": "approved",
                    "approved_by": self.env.uid,
                    "approved_on": approved_on,
                    "original_amount": line.amount,
                }
            )
        return True

    def _apply_adjusted_amount(self, amount):
        # Private path for the adjustment workflow, which has already locked the allocation
        # and validated the change. The public write() still rejects approved-line edits.
        return super().write({"amount": amount})
