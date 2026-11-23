"""Actual donor funding receipts, immutable once recorded.

Recording a receipt tracks money that arrived; it never raises spending authority
and is deliberately decoupled from the allocation/budget capacity protocol. A posted
receipt is corrected only by a linked reversal, never edited or deleted. Duplicate
bank/external references are safe to retry: an identical re-submission returns the
existing receipt, while a conflicting reuse of a reference is rejected.
"""

from odoo import api, fields, models
from odoo.addons.ngo_grants.models.grant import is_grant_manager
from odoo.exceptions import AccessError, UserError, ValidationError

from ..domain.funding_rules import normalize_reference, reference_key, validate_funding_amount


class NgoFundingReceipt(models.Model):
    _name = "ngo.funding.receipt"
    _description = "NGO Donor Funding Receipt"
    _order = "receipt_date desc, id desc"
    _check_company_auto = True

    PROTECTED_CREATE = frozenset(
        {"company_id", "currency_id", "reference_key", "state", "reversal_of_id", "reason"}
    )
    PROTECTED_WRITE = frozenset(
        {
            "grant_id",
            "company_id",
            "currency_id",
            "amount",
            "receipt_date",
            "external_reference",
            "reference_key",
            "state",
            "schedule_id",
            "reversal_of_id",
            "reason",
        }
    )

    grant_id = fields.Many2one(
        "ngo.grant", required=True, ondelete="restrict", index=True, check_company=True
    )
    company_id = fields.Many2one(related="grant_id.company_id", store=True, index=True)
    currency_id = fields.Many2one(related="grant_id.currency_id", store=True)
    schedule_id = fields.Many2one(
        "ngo.funding.schedule",
        ondelete="set null",
        index=True,
        check_company=True,
        string="Planned Installment",
        domain="[('grant_id', '=', grant_id), ('state', '=', 'planned')]",
    )
    amount = fields.Monetary(required=True, currency_field="currency_id")
    receipt_date = fields.Date(required=True, string="Receipt Date")
    external_reference = fields.Char(string="Bank / External Reference")
    # No single-column index: the partial unique index from init() over
    # (company_id, grant_id, reference_key) already serves the create() lookup.
    reference_key = fields.Char(compute="_compute_reference_key", store=True, copy=False)
    state = fields.Selection(
        [("received", "Received"), ("reversed", "Reversed")],
        default="received",
        required=True,
        readonly=True,
        copy=False,
    )
    reversal_of_id = fields.Many2one(
        "ngo.funding.receipt", readonly=True, copy=False, ondelete="restrict"
    )
    is_reversal = fields.Boolean(compute="_compute_is_reversal")
    reason = fields.Char(readonly=True, copy=False, string="Reversal Reason")

    def init(self):
        # Reference uniqueness applies only to active (received) receipts that carry a
        # reference, so a reversed receipt's reference can be recorded again. A partial
        # unique index expresses this; a table constraint cannot. Schema DDL only, with
        # no user-supplied values, so no parameters are interpolated.
        self.env.cr.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS ngo_funding_receipt_active_reference_uniq
            ON ngo_funding_receipt (company_id, grant_id, reference_key)
            WHERE state = 'received' AND reference_key IS NOT NULL
            """
        )

    @api.depends("external_reference")
    def _compute_reference_key(self):
        for receipt in self:
            receipt.reference_key = reference_key(receipt.external_reference)

    @api.depends("reversal_of_id")
    def _compute_is_reversal(self):
        for receipt in self:
            receipt.is_reversal = bool(receipt.reversal_of_id)

    @api.depends("grant_id", "receipt_date")
    def _compute_display_name(self):
        for receipt in self:
            grant_name = receipt.grant_id.name if receipt.grant_id else "?"
            date_str = receipt.receipt_date.strftime("%Y-%m-%d") if receipt.receipt_date else "?"
            receipt.display_name = f"{grant_name} ({date_str})"

    @api.constrains("schedule_id", "grant_id")
    def _check_schedule_grant(self):
        for receipt in self:
            if receipt.schedule_id and receipt.schedule_id.grant_id != receipt.grant_id:
                raise ValidationError(
                    self.env._("The installment must belong to the receipt's grant.")
                )

    @api.model_create_multi
    def create(self, vals_list):
        self._check_manager_access()
        clean_context = {
            key: value
            for key, value in self.env.context.items()
            if key
            not in {
                "default_company_id",
                "default_currency_id",
                "default_reference_key",
                "default_state",
                "default_reversal_of_id",
                "default_reason",
            }
        }
        self = self.with_context(clean_context)
        prepared = []
        prepared_for_input = {}
        reused_existing = {}
        batch_by_ref = {}
        for index, vals in enumerate(vals_list):
            if self.PROTECTED_CREATE.intersection(vals):
                raise AccessError(
                    self.env._("Funding receipt derived, state and reversal fields are managed.")
                )
            values = dict(vals)
            values.setdefault("grant_id", self.env.context.get("default_grant_id"))
            grant = self.env["ngo.grant"].browse(values.get("grant_id"))
            if not grant:
                raise ValidationError(self.env._("A grant is required to record a receipt."))
            grant.check_access("read")
            self._check_grant_eligible(grant)
            self._check_schedule_link(grant, values.get("schedule_id"))
            self._check_amount_value(values.get("amount"))
            values["external_reference"] = normalize_reference(values.get("external_reference"))
            values["receipt_date"] = fields.Date.to_date(values.get("receipt_date"))
            values["state"] = "received"
            ref = reference_key(values["external_reference"])
            if ref:
                existing = self.search(
                    [
                        ("grant_id", "=", grant.id),
                        ("reference_key", "=", ref),
                        ("state", "=", "received"),
                    ],
                    limit=1,
                )
                if existing:
                    if self._is_equivalent(grant, values, existing):
                        reused_existing[index] = existing.id
                        continue
                    raise ValidationError(self._conflict_message())
                if ref in batch_by_ref:
                    twin = prepared[batch_by_ref[ref]]
                    if self._values_match(grant, values, twin):
                        prepared_for_input[index] = batch_by_ref[ref]
                        continue
                    raise ValidationError(self._conflict_message())
                batch_by_ref[ref] = len(prepared)
            prepared_for_input[index] = len(prepared)
            prepared.append(values)
        created = super().create(prepared) if prepared else self.browse()
        created_ids = created.ids
        result_ids = [
            reused_existing[index]
            if index in reused_existing
            else created_ids[prepared_for_input[index]]
            for index in range(len(vals_list))
        ]
        records = self.browse(result_ids)
        created._post_create_validate()
        return records

    def write(self, vals):
        self.check_access("write")
        if self.PROTECTED_WRITE.intersection(vals):
            raise UserError(
                self.env._("Funding receipts are immutable; post a reversal to correct one.")
            )
        return super().write(vals)

    def action_reverse(self, reason=None):
        """Post a linked reversal and move the originals to Reversed, keeping the audit trail."""
        self._check_manager_access()
        self.check_access("write")
        reason = (reason or self.env.context.get("default_reason") or "").strip()
        if not reason:
            raise UserError(self.env._("A reversal reason is required."))
        for receipt in self:
            if receipt.state != "received":
                raise UserError(self.env._("Only received funding receipts can be reversed."))
        reversal_vals = [
            {
                "grant_id": receipt.grant_id.id,
                "amount": receipt.amount,
                "receipt_date": fields.Date.context_today(receipt),
                "schedule_id": receipt.schedule_id.id or False,
                "external_reference": False,
                "state": "reversed",
                "reversal_of_id": receipt.id,
                "reason": reason,
            }
            for receipt in self
        ]
        # Internal counter-entries and the originals' state bypass only the public
        # create/write guards above; the normal ORM ACL already ran via check_access.
        super().create(reversal_vals)
        super().write({"state": "reversed", "reason": reason})
        return True

    @api.ondelete(at_uninstall=False)
    def _no_unlink(self):
        raise UserError(
            self.env._("Funding receipts are retained; reverse them instead of deleting.")
        )

    def copy_data(self, default=None):
        raise UserError(self.env._("Record a new donor funding receipt instead of copying one."))

    def _is_equivalent(self, grant, values, existing):
        return (
            grant.currency_id.compare_amounts(values["amount"], existing.amount) == 0
            and values["receipt_date"] == existing.receipt_date
            and (values.get("schedule_id") or False) == (existing.schedule_id.id or False)
        )

    def _values_match(self, grant, values, other):
        return (
            grant.currency_id.compare_amounts(values["amount"], other["amount"]) == 0
            and values["receipt_date"] == other["receipt_date"]
            and (values.get("schedule_id") or False) == (other.get("schedule_id") or False)
        )

    def _conflict_message(self):
        return self.env._(
            "This bank/external reference is already used by a different receipt on this grant."
        )

    def _check_schedule_link(self, grant, schedule_id):
        """A new receipt may only attach to a planned installment of the same grant.

        Enforced server-side, not only through the form domain, so a direct RPC cannot
        attach a receipt to a cancelled or foreign installment.
        """
        if not schedule_id:
            return
        schedule = self.env["ngo.funding.schedule"].browse(schedule_id)
        if schedule.grant_id != grant or schedule.state != "planned":
            raise ValidationError(
                self.env._("A receipt can only be linked to a planned installment of its grant.")
            )

    def _check_grant_eligible(self, grant):
        if not grant.company_id:
            raise ValidationError(self.env._("The grant has no assigned company."))
        if grant.state == "draft":
            raise ValidationError(
                self.env._("Receipts can only be recorded on submitted, active or closed grants.")
            )

    def _check_amount_value(self, amount):
        try:
            validate_funding_amount(amount)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

    def _post_create_validate(self):
        for receipt in self:
            if receipt.currency_id.compare_amounts(receipt.amount, 0) <= 0:
                raise ValidationError(
                    self.env._("Receipt amount must be positive at currency precision.")
                )

    def _check_manager_access(self):
        if not self.env.su and not is_grant_manager(self.env):
            raise AccessError(
                self.env._("Only Grant Managers can record or reverse donor funding receipts.")
            )
