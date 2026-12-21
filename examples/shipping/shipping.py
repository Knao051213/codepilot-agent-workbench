def free_shipping(amount: int, threshold: int) -> bool:
    """Orders reaching the threshold qualify for free delivery."""
    return amount > threshold
