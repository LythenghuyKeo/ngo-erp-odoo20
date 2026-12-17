from collections import defaultdict

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from psycopg2 import IntegrityError

PURCHASE_USER_GROUP = "purchase.group_purchase_user"


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    ngo_expense_request_id = fields.Many2one(
        "ngo.expense.request",
        string="Approved Expense Request",
        index=True,
        ondelete="restrict",
        check_company=True,
        copy=False,
        groups=PURCHASE_USER_GROUP,
        domain="[('state', '=', 'approved_pending_reservation'), ('company_id', '=', company_id)]",
    )
    ngo_active_expense_request_id = fields.Many2one(
        "ngo.expense.request",
        compute="_compute_ngo_active_expense_request_id",
        store=True,
        index=True,
        copy=False,
        readonly=True,
        check_company=True,
        groups=PURCHASE_USER_GROUP,
    )

    _unique_active_expense_request = models.Constraint(
        "UNIQUE(ngo_active_expense_request_id)",
        "An expense request can have only one active purchase order.",
    )

    @api.depends("ngo_expense_request_id", "state")
    def _compute_ngo_active_expense_request_id(self):
        for order in self:
            order.ngo_active_expense_request_id = (
                order.ngo_expense_request_id if order.state != "cancel" else False
            )

    @api.model_create_multi
    def create(self, vals_list):
        if self.env.context.get("default_ngo_active_expense_request_id"):
            raise AccessError(self.env._("The active expense link is managed by the system."))
        if self.env.context.get("default_ngo_expense_request_id"):
            raise UserError(self.env._("Create the RFQ first, then link it to an expense request."))
        if any("ngo_active_expense_request_id" in values for values in vals_list):
            raise AccessError(self.env._("The active expense link is managed by the system."))
        if any(values.get("ngo_expense_request_id") for values in vals_list):
            raise UserError(self.env._("Create the RFQ first, then link it to an expense request."))
        return super().create(vals_list)

    def write(self, vals):
        if "ngo_active_expense_request_id" in vals:
            raise AccessError(self.env._("The active expense link is managed by the system."))
        if "ngo_expense_request_id" in vals:
            new_request_id = vals["ngo_expense_request_id"]
            if hasattr(new_request_id, "id"):
                new_request_id = new_request_id.id
                vals = {**vals, "ngo_expense_request_id": new_request_id}
            if new_request_id:
                self._check_expense_procurement_user()
            for order in self:
                if (
                    order.ngo_expense_request_id
                    and order.ngo_expense_request_id.id != new_request_id
                ):
                    raise UserError(self.env._("An expense purchase-order reference is immutable."))

        if "state" in vals:
            allowed_linked_states = {"draft", "sent", "to approve", "cancel"}
            confirming = vals["state"] in ("purchase", "done")
            linking_order = vals.get("ngo_expense_request_id")
            if (
                vals["state"] not in allowed_linked_states
                and not confirming
                and (linking_order or any(self.mapped("ngo_expense_request_id")))
            ):
                raise UserError(
                    self.env._("An expense-linked purchase order cannot enter this state.")
                )
            if confirming:
                # Native confirmation, approval and direct RPC writes all reach this check.
                self.filtered("ngo_expense_request_id")._check_expense_confirmation()

        if "ngo_expense_request_id" in vals or vals.get("state"):
            active_request_ids = []
            for order in self:
                request_id = (
                    vals["ngo_expense_request_id"]
                    if "ngo_expense_request_id" in vals
                    else order.ngo_expense_request_id.id
                )
                state = vals.get("state", order.state)
                if request_id and state != "cancel":
                    active_request_ids.append(request_id)
            if len(active_request_ids) != len(set(active_request_ids)):
                raise ValidationError(
                    self.env._("An expense request can have only one active purchase order.")
                )
            for request_id in set(active_request_ids):
                self._check_no_active_expense_order(request_id)

        try:
            with self.env.cr.savepoint():
                result = super().write(vals)
                if {"ngo_expense_request_id", "partner_id", "company_id"}.intersection(vals):
                    self._validate_expense_request_links()
                if vals.get("state") in ("purchase", "done"):
                    self._sync_ngo_commitments()
                self.flush_recordset(["ngo_active_expense_request_id"])
        except IntegrityError as error:
            self._raise_active_link_integrity_error(error)
            raise
        return result

    def unlink(self):
        if any(self.mapped("ngo_expense_request_id")):
            raise UserError(
                self.env._("Purchase orders linked to expense requests must be retained.")
            )
        return super().unlink()

    def _check_expense_procurement_user(self):
        if not self.env.user.has_group(PURCHASE_USER_GROUP):
            raise AccessError(self.env._("Only Purchase Users may link an expense request."))

    def _check_no_active_expense_order(self, request_id):
        existing = self.sudo().search(
            [
                ("ngo_active_expense_request_id", "=", request_id),
                ("id", "not in", self.ids),
            ],
            limit=1,
        )
        if existing:
            raise ValidationError(
                self.env._("An expense request can have only one active purchase order.")
            )

    def _raise_active_link_integrity_error(self, error):
        if (
            getattr(getattr(error, "diag", None), "constraint_name", None)
            == "purchase_order_unique_active_expense_request"
        ):
            raise ValidationError(
                self.env._("An expense request can have only one active purchase order.")
            ) from error

    @api.constrains("amount_total", "currency_id", "ngo_expense_request_id", "state")
    def _check_confirmed_order_within_reservation(self):
        """Keep a confirmed order inside its reservation when lines or currency change later."""
        # sudo: the link field is Purchase User only; read it to decide whether to check.
        linked = self.sudo().filtered(
            lambda order: order.ngo_expense_request_id and order.state in ("purchase", "done")
        )
        self.browse(linked.ids)._check_expense_confirmation()

    def _check_expense_confirmation(self):
        """Require an active reservation that covers the whole order before confirmation."""
        if not self:
            return
        # Purchase users cannot read reservations; elevate only to read these exact requests.
        # sudo: read only the linked requests' own state, not their other records.
        requests = self.mapped("ngo_expense_request_id").sudo()
        reservations = (
            self.env["ngo.funding.reservation"]
            .sudo()  # sudo: restricted model, search limited to these request IDs
            .search([("expense_request_id", "in", requests.ids)])
        )
        # Same allocation lock as reservation release, so confirm and release serialize.
        reservations.mapped("budget_line_id.allocation_id")._lock()
        reservations.invalidate_recordset(["state"])
        requests.invalidate_recordset(["state"])
        reservations_by_request = {
            reservation.expense_request_id.id: reservation for reservation in reservations
        }
        # sudo: read only billed totals of commitments for these exact requests.
        commitments = (
            self.env["ngo.funding.commitment"]
            .sudo()
            .search([("expense_request_id", "in", requests.ids)])
        )
        for order in self:
            request = order.ngo_expense_request_id.sudo()  # sudo: same linked request as above
            reservation = reservations_by_request.get(request.id)
            if (
                request.state != "approved_pending_reservation"
                or not reservation
                or reservation.state != "reserved"
            ):
                raise ValidationError(
                    self.env._("Confirmation requires an active expense reservation.")
                )
            if order.currency_id != reservation.currency_id:
                raise ValidationError(
                    self.env._("The purchase order currency must match the reservation currency.")
                )
            # Amounts already billed against earlier orders of this request were spent
            # from the same reservation, so a replacement order may only use the rest.
            earlier_billed = sum(
                commitment.billed_amount
                for commitment in commitments
                if commitment.expense_request_id == request
                and commitment.purchase_line_id.order_id != order
            )
            if (
                reservation.currency_id.compare_amounts(
                    order.amount_total + earlier_billed,
                    reservation.amount - reservation.released_amount,
                )
                > 0
            ):
                raise ValidationError(
                    self.env._(
                        "The purchase order total exceeds the reserved amount, "
                        "including amounts already billed on earlier orders."
                    )
                )

    def _sync_ngo_commitments(self):
        """Create one commitment per product line of confirmed expense-linked orders.

        Safe to repeat: lines that already have a commitment are skipped, and the
        allocation lock serializes it with confirmation and reservation release.
        """
        # sudo: the link field is Purchase User only; read it to decide what to convert.
        orders = self.sudo().filtered(
            lambda order: order.ngo_expense_request_id and order.state in ("purchase", "done")
        )
        if not orders:
            return
        reservations = (
            self.env["ngo.funding.reservation"]
            .sudo()  # sudo: Purchase Users cannot read reservations; limited to these request IDs
            .search([("expense_request_id", "in", orders.ngo_expense_request_id.ids)])
        )
        reservations.budget_line_id.allocation_id._lock()
        line_by_request = {
            reservation.expense_request_id.id: reservation.budget_line_id
            for reservation in reservations
        }
        # sudo: commitments are system-owned; read only to skip lines already converted.
        commitments = self.env["ngo.funding.commitment"].sudo()
        lines = orders.order_line.filtered(lambda line: not line.display_type)
        existing = commitments.search([("purchase_line_id", "in", lines.ids)]).purchase_line_id
        # The budget line comes from the reservation, never from client input.
        commitments.create(
            [
                {
                    "purchase_line_id": line.id,
                    "expense_request_id": line.order_id.ngo_expense_request_id.id,
                    "budget_line_id": line_by_request[line.order_id.ngo_expense_request_id.id].id,
                }
                for line in lines - existing
            ]
        )

    def _validate_expense_request_links(self):
        linked_orders = self.filtered("ngo_expense_request_id")
        # Purchase users are authorized for the linked requests; reservation rows have
        # restricted reads, so elevate only to check those exact request IDs.
        requests = linked_orders.mapped("ngo_expense_request_id").sudo()
        reservations = (
            self.env["ngo.funding.reservation"]
            .sudo()
            .search([("expense_request_id", "in", requests.ids)])
        )
        # Lock the approved allocations so linking serializes with reservation release.
        allocations = reservations.mapped("budget_line_id.allocation_id")
        allocations._lock()
        reservations.invalidate_recordset(["state"])
        requests.invalidate_recordset(["state"])
        reservations_by_request = {
            reservation.expense_request_id.id: reservation for reservation in reservations
        }
        for order in linked_orders:
            request = order.ngo_expense_request_id.sudo()
            reservation = reservations_by_request.get(request.id)
            if (
                request.state != "approved_pending_reservation"
                or not reservation
                or reservation.state != "reserved"
            ):
                raise ValidationError(
                    self.env._("Only expenses with an active reservation may be linked.")
                )
            if order.state not in ("draft", "sent", "to approve"):
                raise ValidationError(
                    self.env._("Only unconfirmed RFQs may be linked to an expense request.")
                )
            if request.company_id != order.company_id:
                raise ValidationError(
                    self.env._("The purchase order and expense request must belong to one company.")
                )
            if not request.vendor_id:
                raise ValidationError(
                    self.env._("The expense request must have a vendor before procurement.")
                )
            if request.vendor_id.commercial_partner_id != order.partner_id.commercial_partner_id:
                raise ValidationError(
                    self.env._("The purchase-order vendor must match the expense request vendor.")
                )

        if not linked_orders:
            return

        commitments = (
            self.env["ngo.funding.commitment"]
            .sudo()
            .search([("purchase_line_id.order_id", "in", linked_orders.ids)])
        )
        commitments_by_order = defaultdict(list)
        for commitment in commitments:
            order_id = commitment.purchase_line_id.order_id.id
            commitments_by_order[order_id].append(commitment)

        for order in linked_orders:
            request = order.ngo_expense_request_id.sudo()
            for commitment in commitments_by_order[order.id]:
                if (
                    commitment.grant_id != request.grant_id
                    or commitment.allocation_id.project_id != request.project_id
                    or (commitment.expense_request_id and commitment.expense_request_id != request)
                ):
                    raise ValidationError(
                        self.env._(
                            "Existing funding records must match the linked expense request."
                        )
                    )
