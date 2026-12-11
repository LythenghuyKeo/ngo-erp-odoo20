"""Budget exposure calculations without ORM dependencies."""


def open_commitment(cost, billed, released, closed):
    return 0 if closed else max(0, cost - billed - released)


def available(budget, actual, open_total):
    return budget - actual - open_total
