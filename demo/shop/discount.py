def discount(amount, rates):
    """Use the highest qualifying threshold, independent of input order."""
    thresholds = [t for t in rates if amount >= t]
    if not thresholds:
        return 0
    return amount * rates[max(thresholds)] // 100
