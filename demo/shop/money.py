from decimal import Decimal, ROUND_HALF_UP


def cents(text):
    """Convert a decimal currency string to integer cents, rounding ties up."""
    amount = Decimal(text) * 100
    return int(amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
