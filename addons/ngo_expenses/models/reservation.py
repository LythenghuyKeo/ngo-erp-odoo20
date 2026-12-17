"""Atomic reservations of approved NGO budget lines for expense requests."""

import math

from odoo import api, fields, models
from odoo.addons.ngo_projects.models.access import check_funding_approver
from odoo.exceptions import AccessError, UserError, ValidationError

from ..domain.reservation_rules import BalanceChanged, ReleaseError, plan_release


class NgoFundingReservation(models.Model):
    _name = "ngo.funding.reservation"
    _description = "NGO Expense Funding Reservation"
    _order = "id"
    _check_company_auto = True

    expense_request_id = fields.Many2one(
        "ngo.expense.request",
        required=True,
        index=True,
        ondelete="restrict",
        copy=False,
        check_company=True,
    )
    budget_line_id = fields.Many2one(
        "ngo.budget.line",
        required=True,
        index=True,
        ondelete="restrict",
        copy=False,
        check_company=True,
    )
    company_id = fields.Many2one(
        "res.company",
        related="expense_request_id.company_id",
        store=True,
        index=True,
    )
    currency_id = fields.Many2one(
        "res.currency",
        related="budget_line_id.currency_id",
        store=True,
    )
    amount = fields.Monetary(required=True, currency_field="currency_id", readonly=True)
    open_amount = fields.Monetary(
        currency_field="currency_id",
        compute="_compute_open_amount",
        store=True,
        readonly=True,
        help="Amount this reservation still blocks on its budget line.",
    )
    released_amount = fields.Monetary(
        currency_field="currency_id",
        compute="_compute_released_amount",
        store=True,
        readonly=True,
        help="Total freed by retained partial and final releases.",
    )
    release_ids = fields.One2many(
        "ngo.funding.reservation.release", "reservation_id", readonly=True, copy=False
    )
    state = fields.Selection(
        [("reserved", "Reserved"), ("released", "Released")],
        required=True,
        readonly=True,
        index=True,
        copy=False,
    )
    reserved_by = fields.Many2one(
        "res.users", required=True, readonly=True, ondelete="restrict", copy=False
    )
    reserved_on = fields.Datetime(required=True, readonly=True, copy=False)
    released_by = fields.Many2one("res.users", readonly=True, ondelete="restrict", copy=False)
    released_on = fields.Datetime(readonly=True, copy=False)
    release_reason = fields.Text(readonly=True, copy=False)

    _unique_expense_request = models.Constraint(
        "UNIQUE(expense_request_id)",
        "An expense request can have only one funding reservation.",
    )

    @api.depends("release_ids.amount")
    def _compute_released_amount(self):
        for reservation in self:
            reservation.released_amount = sum(reservation.release_ids.mapped("amount"))

    @api.depends("amount", "state", "released_amount")
    def _compute_open_amount(self):
        for reservation in self:
            reservation.open_amount = (
                reservation.currency_id.round(reservation.amount - reservation.released_amount)
                if reservation.state == "reserved"
                else 0.0
            )

    @api.constrains("amount", "released_amount")
    def _check_released_within_amount(self):
        for reservation in self:
            if (
                reservation.currency_id.compare_amounts(
                    reservation.released_amount, reservation.amount
                )
                > 0
                or reservation.currency_id.compare_amounts(reservation.released_amount, 0) < 0
            ):
                raise ValidationError(
                    self.env._("Released amounts cannot exceed the reserved amount.")
                )

    @api.model_create_multi
    def create(self, vals_list):
        raise AccessError(self.env._("Reservations are created only by final expense approval."))

    def write(self, vals):
        raise AccessError(
            self.env._("Funding reservations can only be changed by workflow actions.")
        )

    @api.ondelete(at_uninstall=False)
    def _unlink_retained_reservation(self):
        raise UserError(self.env._("Funding reservation records are retained."))

    def copy_data(self, default=None):
        raise UserError(self.env._("Funding reservations cannot be duplicated."))

    @api.constrains(
        "expense_request_id",
        "budget_line_id",
        "amount",
        "state",
        "reserved_by",
        "reserved_on",
        "released_by",
        "released_on",
        "release_reason",
    )
    def _check_reservation_integrity(self):
        for reservation in self:
            request = reservation.expense_request_id
            line = reservation.budget_line_id
            currency = reservation.currency_id
            expected_request_state = (
                "approved_pending_reservation"
                if reservation.state == "reserved"
                else "reservation_released"
            )
            if (
                request.state != expected_request_state
                or not request.project_id
                or line.grant_id != request.grant_id
                or line.project_id != request.project_id
                or line.category_id != request.category_id
                or line.company_id != request.company_id
                or line.currency_id != request.currency_id
                or line.state != "approved"
                or not line.approved_by
                or not line.approved_on
                or line.allocation_id.state != "approved"
            ):
                raise ValidationError(
                    self.env._("A reservation must match an approved budget line for its request.")
                )
            if (
                not math.isfinite(reservation.amount)
                or currency.compare_amounts(reservation.amount, 0) <= 0
                or currency.compare_amounts(reservation.amount, request.amount) != 0
            ):
                raise ValidationError(
                    self.env._("The reservation amount must match the positive expense amount.")
                )
            approvals = request.approval_event_ids.filtered(
                lambda event: event.stage == "grant_approver" and event.outcome == "approved"
            )
            final_approval = approvals[-1:] if approvals else approvals
            if (
                not final_approval
                or final_approval.actor_id != reservation.reserved_by
                or not reservation.reserved_on
            ):
                raise ValidationError(
                    self.env._("A reservation must retain its final approval evidence.")
                )
            if reservation.state == "reserved":
                if reservation.released_by or reservation.released_on or reservation.release_reason:
                    raise ValidationError(
                        self.env._("An active reservation cannot contain release details.")
                    )
            elif reservation.state == "released":
                if (
                    not reservation.released_by
                    or not reservation.released_on
                    or not (reservation.release_reason or "").strip()
                ):
                    raise ValidationError(
                        self.env._("A released reservation requires an actor, time, and reason.")
                    )

    @api.model
    def _resolve_budget_line(self, request):
        if not request.project_id:
            raise ValidationError(self.env._("Select a project before final expense approval."))
        if request.company_id not in self.env.user.company_ids:
            raise AccessError(self.env._("The expense request is outside your allowed companies."))
        domain = [
            ("grant_id", "=", request.grant_id.id),
            ("project_id", "=", request.project_id.id),
            ("category_id", "=", request.category_id.id),
            ("company_id", "=", request.company_id.id),
            ("state", "=", "approved"),
            ("approved_by", "!=", False),
            ("approved_on", "!=", False),
            ("allocation_id.state", "=", "approved"),
        ]
        # The Grant Approver has already passed request workflow authorization. Search
        # only this exact funding tuple because project allocation read rules are tighter.
        lines = self.env["ngo.budget.line"].sudo().search(domain, limit=2)
        if len(lines) != 1 or lines.currency_id != request.currency_id:
            raise ValidationError(
                self.env._("No unique approved budget line matches this expense request.")
            )
        return lines

    @api.model
    def _reserve_for_requests(self, requests):
        requests = requests.exists()
        if not requests:
            return True

        pending = []
        request_ids = requests.ids
        # Reservation reads are restricted; inspect only this authorized request batch.
        existing_by_request = {
            reservation.expense_request_id.id: reservation
            for reservation in self.sudo().search([("expense_request_id", "in", request_ids)])
        }
        for request in requests:
            request.check_access("read")
            request._check_stage_reviewer("grant_approver")
            if request.state != "approved_pending_reservation":
                raise UserError(self.env._("Only finally approved expenses can be reserved."))
            line = self._resolve_budget_line(request)
            existing = existing_by_request.get(request.id)
            if existing:
                if (
                    existing.state != "reserved"
                    or existing.budget_line_id != line
                    or line.currency_id.compare_amounts(existing.amount, request.amount) != 0
                ):
                    raise UserError(
                        self.env._("This expense request already has a different reservation.")
                    )
                continue
            pending.append((request, line))

        if not pending:
            return True

        # These exact lines were resolved and company-checked above; the private calculator
        # revalidates their approval and company before returning any capacity.
        lines = (
            self.env["ngo.budget.line"]
            .sudo()
            .browse(sorted({line.id for _request, line in pending}))
        )
        lines.mapped("allocation_id")._lock()
        lines.invalidate_recordset()
        # The private calculator requires sudo and returns only availability for these lines.
        available_by_line = (
            self.env["ngo.budget.availability"].sudo()._reservation_availability(lines)
        )

        requested_by_line = {}
        for request, line in pending:
            currency = line.currency_id
            requested_by_line[line.id] = currency.round(
                requested_by_line.get(line.id, 0.0) + request.amount
            )
        for line in lines:
            if (
                line.currency_id.compare_amounts(
                    requested_by_line[line.id], available_by_line[line.id]
                )
                > 0
            ):
                raise ValidationError(
                    self.env._("Insufficient available budget for this expense request.")
                )

        reserved_on = fields.Datetime.now()
        values = [
            {
                "expense_request_id": request.id,
                "budget_line_id": line.id,
                "amount": line.currency_id.round(request.amount),
                "state": "reserved",
                "reserved_by": self.env.uid,
                "reserved_on": reserved_on,
            }
            for request, line in pending
        ]
        # The workflow has authorized these exact requests and lines. Elevate only
        # the append so approval roles do not receive general reservation write access.
        super(NgoFundingReservation, self.sudo()).create(values)
        return True

    def action_release(self, reason, amount=None, expected_open_amount=None):
        """Free part or all of the open balance; the whole balance when ``amount`` is omitted.

        ``expected_open_amount`` is the balance the approver saw. A different current balance
        rejects the call, so a retried or double-clicked release cannot free money twice.
        """
        check_funding_approver(self.env)
        self.ensure_one()
        self.check_access("read")
        if not isinstance(reason, str) or not reason.strip():
            raise ValidationError(self.env._("A release reason is required."))
        # sudo: role and company access were checked above; elevation is only for the audited write.
        reservation = self.sudo()
        # Lock before reading the balance so release serializes with approval and confirmation.
        reservation.budget_line_id.allocation_id._lock()
        reservation.invalidate_recordset()
        if reservation.state != "reserved":
            raise UserError(self.env._("Only active reservations can be released."))
        with self.env.cr.savepoint():
            reservation._check_release_allowed()
            balance = reservation.open_amount
            try:
                release_amount, is_final = plan_release(
                    balance, amount, expected_open_amount, reservation.currency_id.rounding
                )
            except BalanceChanged as error:
                raise UserError(
                    self.env._(
                        "The open balance is now %(balance)s. Reload and try again.",
                        balance=balance,
                    )
                ) from error
            except ReleaseError as error:
                raise ValidationError(
                    self.env._("Release at most the open balance of %(balance)s.", balance=balance)
                ) from error
            now = fields.Datetime.now()
            # sudo: history rows are system-owned; only this authorized release creates one.
            self.env["ngo.funding.reservation.release"].sudo().create(
                {
                    "reservation_id": reservation.id,
                    "amount": reservation.currency_id.round(release_amount),
                    "balance_before": balance,
                    "is_final": is_final,
                    "reason": reason.strip(),
                    "released_by": self.env.uid,
                    "released_on": now,
                }
            )
            if is_final:
                reservation.expense_request_id._mark_reservation_released()
                super(NgoFundingReservation, reservation).write(
                    {
                        "state": "released",
                        "released_by": self.env.uid,
                        "released_on": now,
                        "release_reason": reason.strip(),
                    }
                )
        return True

    def _check_release_allowed(self):
        return True
