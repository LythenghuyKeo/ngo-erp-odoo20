"""Backfill the approval-time amount of budget lines approved before NGO-29."""


def migrate(cr, version):
    # Lines approved before adjustments existed have never changed amount, so their
    # current amount is their original amount. Draft lines get it when approved.
    cr.execute(
        "UPDATE ngo_budget_line SET original_amount = amount "
        "WHERE state IN ('approved', 'closed') AND original_amount IS NULL"
    )
