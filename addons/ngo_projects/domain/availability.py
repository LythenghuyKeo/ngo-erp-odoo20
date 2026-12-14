"""Budget exposure calculations without ORM dependencies."""


def open_commitment(cost, billed, released, closed):
    return 0 if closed else max(0, cost - billed - released)


def reservation_open(amount, billed, carried_by_live_order):
    """Exposure a reservation still blocks once orders may carry it as commitments."""
    return 0 if carried_by_live_order else max(0, amount - billed)


def available(budget, actual, open_total):
    return budget - actual - open_total
