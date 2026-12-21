from .labels import group_lines, normalize


def charge(rows, catalog):
    """Compute the amount due in cents."""
    prices = {normalize(sku): price for sku, price in catalog.items()}
    return sum(prices[sku] * units for sku, units in group_lines(rows).items())
