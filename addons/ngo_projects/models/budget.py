"""Odoo ORM adapters for budget categories and lines."""

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from ..domain.budget_rules import (
    next_budget_state,
    validate_budget_category_code,
    validate_budget_category_description,
    validate_budget_category_name,
    validate_budget_line_amount,
)
from .access import check_funding_approver, is_funding_approver, is_ngo_manager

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
            if not self.env.su and company_id not in self.env.companies.ids:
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
        self.check_access("write")
        if "active" in vals:
            # Serialize selection/approval with archival; no financial values read.
            self.flush_recordset()
            self.env.cr.execute(
                "SELECT id FROM ngo_budget_category WHERE id = ANY(%s) ORDER BY id FOR UPDATE",
                [sorted(self.ids)],
            )
            self.invalidate_recordset()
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
    _check_company_auto = True

    allocation_id = fields.Many2one(
        "ngo.project.grant.allocation", required=True, ondelete="restrict", check_company=True
    )
    category_id = fields.Many2one(
        "ngo.budget.category",
        required=True,
        ondelete="restrict",
        check_company=True,
        domain="[('company_id', '=', company_id), ('active', '=', True)]",
    )
    amount = fields.Monetary(required=True, currency_field="currency_id")
    currency_id = fields.Many2one(related="allocation_id.currency_id", store=True, readonly=True)
    grant_id = fields.Many2one(related="allocation_id.grant_id", store=True, readonly=True)
    project_id = fields.Many2one(related="allocation_id.project_id", store=True, readonly=True)
    company_id = fields.Many2one(related="allocation_id.company_id", store=True, readonly=True)
    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("approved", "Approved"),
            ("closed", "Closed"),
            ("cancelled", "Cancelled"),
        ],
        default="draft",
        required=True,
        readonly=True,
        copy=False,
    )
    ever_approved = fields.Boolean(readonly=True, copy=False)
    legacy_review_required = fields.Boolean(readonly=True, copy=False)
    approved_by = fields.Many2one("res.users", readonly=True, copy=False, ondelete="restrict")
    approved_on = fields.Datetime(readonly=True, copy=False)
    decision_reason = fields.Text(copy=False)
    event_ids = fields.One2many("ngo.budget.event", "budget_id", readonly=True, copy=False)

    _allocation_category_unique = models.Constraint(
        "UNIQUE(allocation_id, category_id)",
        "A budget line already exists for this allocation and category.",
    )
    _amount_nonnegative = models.Constraint(
        "CHECK(amount >= 0 AND amount < 'Infinity'::float8)",
        "Budget amount must be finite and nonnegative.",
    )

    _managed = frozenset(
        {
            "currency_id",
            "grant_id",
            "project_id",
            "company_id",
            "ever_approved",
            "legacy_review_required",
            "approved_by",
            "approved_on",
            "event_ids",
            "create_uid",
            "create_date",
            "write_uid",
            "write_date",
        }
    )

    def _check_editor(self, creating=False):
        for line in self:
            if self.env.su:
                continue
            if not creating and is_funding_approver(self.env):
                continue
            if (
                not is_ngo_manager(self.env)
                or line.project_id.user_id != self.env.user
                or line.ever_approved
            ):
                raise AccessError(
                    self.env._(
                        "Only assigned Project Managers prepare new budgets; Funding Approvers amend reviewed budgets."
                    )
                )

    def _lock(self):
        self.allocation_id._lock()
        self._lock_categories(self.category_id.ids)
        self.env.cr.execute(
            "SELECT id FROM ngo_budget_line WHERE id = ANY(%s) ORDER BY id FOR UPDATE",
            [sorted(self.ids)],
        )
        self.invalidate_recordset()

    @api.model
    def _lock_categories(self, ids):
        # A write lock on category rows makes concurrent archival cause a retry
        # under repeatable-read isolation rather than validating stale activity.
        self.env.flush_all()
        self.env.cr.execute(
            "SELECT id FROM ngo_budget_category WHERE id = ANY(%s) ORDER BY id FOR UPDATE",
            [sorted(set(ids))],
        )
        self.env["ngo.budget.category"].browse(ids).invalidate_recordset()

    def _validate_values(self, fresh=False):
        for line in self:
            allocation, category = line.allocation_id, line.category_id
            allocation.check_access("read")
            category.check_access("read")
            if not allocation or not category or category.company_id != allocation.company_id:
                raise ValidationError(
                    self.env._("Budget category and allocation companies must match.")
                )
            if not self.env.su and allocation.company_id not in self.env.companies:
                raise AccessError(self.env._("The budget company is not enabled."))
            if allocation.currency_id != allocation.company_id.currency_id:
                raise ValidationError(
                    self.env._("Budget must use the allocation company currency.")
                )
            try:
                validate_budget_line_amount(line.amount)
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc
            if fresh and not category.active:
                raise ValidationError(
                    self.env._("New budget authorization requires an active category.")
                )

    @api.model_create_multi
    def create(self, vals_list):
        clean = {
            k: v
            for k, v in self.env.context.items()
            if k not in {f"default_{name}" for name in self._managed | {"decision_reason"}}
        }
        self = self.with_context(clean)
        values_list = []
        for vals in vals_list:
            if self._managed.intersection(vals):
                raise AccessError(self.env._("Budget derived and audit fields are server-managed."))
            if vals.get("state", self.env.context.get("default_state", "draft")) != "draft":
                raise UserError(self.env._("Budgets must be created in Draft."))
            values = dict(vals)
            for name in ("allocation_id", "category_id", "amount"):
                values.setdefault(name, self.default_get([name]).get(name))
            values.update(
                state="draft",
                ever_approved=False,
                legacy_review_required=False,
                approved_by=False,
                approved_on=False,
                decision_reason=False,
            )
            candidate = self.new(values)
            candidate._validate_values(fresh=True)
            candidate._check_editor(creating=True)
            values_list.append(values)
        allocations = self.env["ngo.project.grant.allocation"].browse(
            sorted({v["allocation_id"] for v in values_list})
        )
        allocations._lock()
        self._lock_categories([v["category_id"] for v in values_list])
        with self.env.cr.savepoint():
            lines = super().create(values_list)
            lines._validate_values(fresh=True)
            lines._check_editor(creating=True)
        return lines

    def write(self, vals):
        self.check_access("write")
        if self._managed.intersection(vals) or {"allocation_id", "category_id"}.intersection(vals):
            raise AccessError(
                self.env._("Budget identity, derived and audit fields cannot change.")
            )
        if "state" in vals:
            raise UserError(self.env._("Use budget decision actions to change state."))
        self._lock()
        self._check_editor()
        if set(vals) - {"decision_reason"} and any(line.state != "draft" for line in self):
            raise UserError(self.env._("Return the budget to Draft before amending it."))
        if "decision_reason" in vals:
            check_funding_approver(self.env)
        with self.env.cr.savepoint():
            result = super().write(vals)
            self._validate_values()
        return result

    @api.model
    def _held(self, allocation_ids):
        # Complete private integrity set includes caller-hidden siblings; never
        # return this privileged recordset through a public action or computed field.
        return (
            self.sudo()
            .with_context(active_test=False)
            .search(
                [
                    ("allocation_id", "in", list(allocation_ids)),
                    ("state", "in", ["approved", "closed"]),
                ]
            )
        )

    def _validate_capacity(self):
        held = self._held(self.allocation_id.ids)
        for allocation in self.allocation_id:
            children = held.filtered(lambda line: line.allocation_id == allocation)
            if children and allocation.state != "approved":
                raise ValidationError(
                    self.env._("Authorized budgets require an Approved allocation.")
                )
            if (
                allocation.currency_id.compare_amounts(
                    sum(children.mapped("amount")), allocation.amount
                )
                > 0
            ):
                raise ValidationError(
                    self.env._("Authorized category budgets exceed the allocation.")
                )

    def _decide(self, action):
        check_funding_approver(self.env)
        self.check_access("write")
        self._lock()
        targets = {}
        for line in self:
            try:
                targets[line.id] = next_budget_state(
                    line.state, action, line.legacy_review_required
                )
            except ValueError as exc:
                raise UserError(str(exc)) from exc
            if action != "approve" and not (line.decision_reason or "").strip():
                raise ValidationError(self.env._("Provide a reason for this budget decision."))
        if action in {"approve", "review"}:
            self._validate_values(fresh=True)
            self.allocation_id._validate_integrity()
            for line in self:
                allocation = line.allocation_id
                if (
                    allocation.state != "approved"
                    or allocation.grant_id.state != "active"
                    or not allocation.project_id.active
                ):
                    raise UserError(
                        self.env._(
                            "Approval requires an Approved allocation, Active grant and unarchived project."
                        )
                    )
                if line.currency_id.compare_amounts(line.amount, 0) <= 0:
                    raise ValidationError(
                        self.env._("Approved budget must be positive at currency precision.")
                    )
        # Savepoint also restores earlier batch members and audit rows if a later
        # validation fails and an RPC caller catches the exception.
        with self.env.cr.savepoint():
            now, actor = fields.Datetime.now(), self.env.uid
            events = []
            for line in self:
                values = {"state": targets[line.id], "decision_reason": False}
                events.append(
                    {
                        "budget_id": line.id,
                        "company_id": line.company_id.id,
                        "category_id": line.category_id.id,
                        "old_state": line.state,
                        "new_state": targets[line.id],
                        "action": action,
                        "actor_id": actor,
                        "decided_on": now,
                        "reason": (line.decision_reason or "").strip(),
                        "amount": line.amount,
                        "currency_id": line.currency_id.id,
                        "was_legacy": line.legacy_review_required,
                    }
                )
                if action in {"approve", "review"}:
                    values.update(
                        ever_approved=True,
                        approved_by=actor,
                        approved_on=now,
                        legacy_review_required=False,
                    )
                elif action == "return":
                    values["legacy_review_required"] = False
                super(NgoBudgetLine, line).write(values)
            if action in {"approve", "review", "reopen", "close"}:
                self._validate_capacity()
            self.env["ngo.budget.event"]._append(events)
        return True

    def action_approve(self):
        return self._decide("approve")

    def action_return_to_draft(self):
        return self._decide("return")

    def action_cancel(self):
        return self._decide("cancel")

    def action_close(self):
        return self._decide("close")

    def action_reopen(self):
        return self._decide("reopen")

    def action_review_legacy(self):
        return self._decide("review")

    def unlink(self):
        self.check_access("unlink")
        self._lock()
        self._check_editor()
        if any(line.state != "draft" or line.ever_approved or line.event_ids for line in self):
            raise UserError(self.env._("Decided budgets must be retained."))
        return super().unlink()

    def copy_data(self, default=None):
        raise UserError(
            self.env._("Create an explicit budget line instead of copying authorization.")
        )
