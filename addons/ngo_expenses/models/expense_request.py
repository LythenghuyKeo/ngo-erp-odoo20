"""Expense request model for NGO budget tracking."""

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from ..domain.expense_rules import (
    validate_expense_amount,
    validate_expense_date,
    validate_expense_description,
)

EXPENSE_MANAGER_GROUP = "ngo_expenses.group_expense_manager"
GRANT_APPROVER_GROUP = "ngo_grants.group_grant_approver"


class ExpenseRequest(models.Model):
    _name = "ngo.expense.request"
    _description = "NGO Expense Request"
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
    vendor_id = fields.Many2one(
        "res.partner",
        string="Vendor",
        ondelete="restrict",
        check_company=True,
        copy=False,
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
        [
            ("draft", "Draft"),
            ("pending_manager", "Pending Expense Manager"),
            ("pending_grant_approver", "Pending Grant Approver"),
            ("approved_pending_reservation", "Approved Pending Reservation"),
            ("reservation_released", "Reservation Released"),
            ("rejected", "Rejected"),
        ],
        required=True,
        readonly=True,
        copy=False,
        default="draft",
    )
    review_reason = fields.Text(copy=False)
    approval_event_ids = fields.One2many(
        "ngo.expense.approval.event", "request_id", readonly=True, copy=False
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
            if {"review_reason", "approval_event_ids"}.intersection(values):
                raise AccessError(_("Review reasons and approval history are workflow-managed."))
            for field_name in ("grant_id", "category_id", "expense_date", "description"):
                if not values.get(field_name):
                    raise ValidationError(_("Expense field %s is required.", field_name))
            values["description"] = self._normalize_description(values["description"])
            values["requester_id"] = self.env.uid
            self._check_amount_value(values.get("amount"))
            prepared.append(values)
        self._lock_funding(prepared)
        requests = super().create(prepared)
        requests._validate_links(check_category_active=True)
        requests._validate_vendor_company()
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
        if "vendor_id" in vals and any(request.state != "draft" for request in self):
            raise UserError(_("The vendor cannot be changed after submission."))
        if "review_reason" in vals:
            if set(vals) != {"review_reason"}:
                raise UserError(_("A review reason must be updated separately from request data."))
            self.check_access("write")
            self.invalidate_recordset(["state", "requester_id", "vendor_id"])
            for request in self:
                request._check_stage_reviewer()
            reason = vals["review_reason"]
            if reason is not False and reason is not None and not isinstance(reason, str):
                raise ValidationError(_("A review reason must be text."))
            return super().write({"review_reason": reason.strip() or False if reason else False})
        if self.IMMUTABLE.intersection(vals):
            raise UserError(_("Grant, project, company, currency and state cannot be changed."))
        if any(request.state != "draft" for request in self):
            raise UserError(_("Only draft expense requests can be edited."))
        if "amount" in vals:
            self._check_amount_value(vals["amount"])
        if "description" in vals:
            vals = {**vals, "description": self._normalize_description(vals["description"])}
        result = super().write(vals)
        self._validate_links(check_category_active="category_id" in vals)
        if "vendor_id" in vals:
            self._validate_vendor_company()
        return result

    def action_submit(self):
        self.check_access("write")
        self.invalidate_recordset(["state", "requester_id"])
        for request in self:
            if request.requester_id != self.env.user:
                raise AccessError(_("Only the requester can submit this expense request."))
            if request.state != "draft":
                raise UserError(_("Only draft expense requests can be submitted."))
            if not request.vendor_id:
                raise ValidationError(_("Select a vendor before submitting an expense request."))
            request._validate_vendor_company()
        self._lock_approval_funding()
        self.invalidate_recordset(["state", "requester_id", "vendor_id"])
        for request in self:
            if request.requester_id != self.env.user:
                raise AccessError(_("Only the requester can submit this expense request."))
            if request.state != "draft":
                raise UserError(_("Only draft expense requests can be submitted."))
            if not request.vendor_id:
                raise ValidationError(_("Select a vendor before submitting an expense request."))
            request._validate_vendor_company()
            request._validate_links(check_category_active=False)
        return self._record_transitions(
            [(request, "pending_manager", "requester", "submitted", False) for request in self]
        )

    def action_approve(self, reason=None):
        self.check_access("write")
        self._preauthorize_decisions()
        explicit_reason = self._normalize_optional_reason(reason)
        self._lock_approval_funding()
        self.invalidate_recordset(["state", "requester_id", "review_reason"])
        transitions = []
        reservations = self.browse()
        for request in self:
            stage = request._approval_stage()
            target = (
                "pending_grant_approver"
                if stage == "expense_manager"
                else "approved_pending_reservation"
            )
            request._check_stage_reviewer(stage)
            if stage == "grant_approver" and not request.project_id:
                raise ValidationError(_("Select a project before final expense approval."))
            # Grant Approvers need workflow rights, not broad project-read access.
            request.sudo()._validate_links(check_category_active=False)
            decision_reason = (
                explicit_reason
                if reason is not None
                else self._normalize_optional_reason(request.review_reason)
            )
            transitions.append((request, target, stage, "approved", decision_reason))
            if target == "approved_pending_reservation":
                reservations |= request
        with self.env.cr.savepoint():
            self._record_transitions(transitions)
            self.env["ngo.funding.reservation"]._reserve_for_requests(reservations)
        return True

    def _mark_reservation_released(self):
        self.ensure_one()
        self.invalidate_recordset(["state"])
        if self.state != "approved_pending_reservation":
            raise UserError(_("Only actively reserved expenses can be released."))
        # The authorized reservation workflow owns this terminal state transition.
        return super(ExpenseRequest, self.sudo()).write({"state": "reservation_released"})

    def action_reject(self, reason=None):
        return self._decide_with_reason("rejected", "rejected", reason)

    def action_return(self, reason=None):
        return self._decide_with_reason("draft", "returned", reason)

    def _decide_with_reason(self, target, outcome, reason):
        self.check_access("write")
        self._preauthorize_decisions()
        explicit_reason = self._normalize_optional_reason(reason)
        self._lock_approval_funding()
        self.invalidate_recordset(["state", "requester_id", "review_reason"])
        transitions = []
        for request in self:
            stage = request._approval_stage()
            request._check_stage_reviewer(stage)
            decision_reason = (
                explicit_reason
                if reason is not None
                else self._normalize_optional_reason(request.review_reason)
            )
            if not decision_reason:
                raise ValidationError(_("A reason is required to reject or return a request."))
            transitions.append((request, target, stage, outcome, decision_reason))
        return self._record_transitions(transitions)

    def _lock_approval_funding(self):
        self._lock_funding(
            [
                {"grant_id": request.grant_id.id, "project_id": request.project_id.id}
                for request in self
            ]
        )

    def _preauthorize_decisions(self):
        self.invalidate_recordset(["state", "requester_id"])
        for request in self:
            stage = request._approval_stage()
            if not stage:
                raise UserError(_("Only requests awaiting a decision can be processed."))
            request._check_stage_reviewer(stage)

    def _approval_stage(self):
        self.ensure_one()
        return {
            "pending_manager": "expense_manager",
            "pending_grant_approver": "grant_approver",
        }.get(self.state)

    def _check_stage_reviewer(self, stage=None):
        self.ensure_one()
        if self.requester_id == self.env.user:
            raise AccessError(_("Requesters cannot approve, reject, or return their own requests."))
        if stage is None:
            stage = self._approval_stage()
        if stage == "expense_manager":
            allowed = self.env.user.has_group(EXPENSE_MANAGER_GROUP)
            role = _("Only Expense Managers may decide at the manager stage.")
        elif stage == "grant_approver":
            allowed = self.env.user.has_group(GRANT_APPROVER_GROUP)
            role = _("Only Grant Approvers may decide at the grant approval stage.")
        else:
            raise UserError(_("This request is not awaiting a reviewer decision."))
        if not allowed:
            raise AccessError(role)
        if stage == "grant_approver" and self._manager_approver_id() == self.env.uid:
            raise AccessError(
                _("The Grant Approver must differ from the Expense Manager who approved first.")
            )

    def _manager_approver_id(self):
        self.ensure_one()
        events = self.approval_event_ids
        last_submission = events.filtered(lambda item: item.outcome == "submitted")[-1:]
        manager_events = events.filtered(
            lambda item: item.stage == "expense_manager" and item.outcome == "approved"
        )
        if last_submission:
            manager_events = manager_events.filtered(lambda item: item.id > last_submission.id)
        event = manager_events[-1:]
        if not event:
            raise UserError(_("The manager approval history is missing."))
        return event.actor_id.id

    @staticmethod
    def _normalize_optional_reason(reason):
        if reason is None or reason is False:
            return False
        if not isinstance(reason, str):
            raise ValidationError(_("A decision reason must be text."))
        return reason.strip() or False

    def _record_transitions(self, transitions):
        for request, target, stage, outcome, reason in transitions:
            super(ExpenseRequest, request).write({"state": target, "review_reason": False})
            self.env["ngo.expense.approval.event"]._append(
                request, stage, outcome, self.env.uid, reason
            )
        return True

    @api.ondelete(at_uninstall=False)
    def _unlink_only_draft(self):
        if any(request.state != "draft" for request in self):
            raise UserError(_("Only draft expense requests can be deleted."))
        if any(request.approval_event_ids for request in self):
            raise UserError(_("Expense requests with approval history cannot be deleted."))

    def _normalize_description(self, description):
        try:
            return validate_expense_description(description)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

    def _validate_vendor_company(self):
        for request in self.filtered("vendor_id"):
            if request.vendor_id.company_id and request.vendor_id.company_id != request.company_id:
                raise ValidationError(
                    _("The expense request vendor must belong to the grant company.")
                )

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
                normalized_description = validate_expense_description(request.description)
                if normalized_description != request.description:
                    raise ValueError(_("Expense description must be trimmed before submission."))
                validate_expense_amount(request.amount)
                validate_expense_date(request.expense_date, *period)
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc

            if request.currency_id.compare_amounts(request.amount, 0) <= 0:
                raise ValidationError(_("Expense amount must be positive at currency precision."))
