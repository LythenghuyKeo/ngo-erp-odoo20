from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Record a final release row for reservations released before releases were itemised.

    The freed amount is the reservation less whatever the request's commitments had billed,
    which is what the old whole-reservation release left outstanding.
    """
    env = api.Environment(cr, SUPERUSER_ID, {})
    reservations = env["ngo.funding.reservation"].search(
        [("state", "=", "released"), ("release_ids", "=", False)]
    )
    values = []
    for reservation in reservations:
        billed = sum(reservation.expense_request_id.ngo_commitment_ids.mapped("billed_amount"))
        freed = max(0.0, reservation.amount - billed)
        values.append(
            {
                "reservation_id": reservation.id,
                "amount": freed,
                "balance_before": freed,
                "is_final": True,
                "reason": reservation.release_reason,
                "released_by": reservation.released_by.id,
                "released_on": reservation.released_on,
            }
        )
    env["ngo.funding.reservation.release"].create(values)
