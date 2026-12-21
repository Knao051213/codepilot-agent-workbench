def normalize(code):
    """SKU identifiers are case-insensitive and ignore outside whitespace."""
    return code.strip().upper()


def group_lines(rows):
    """Add units for equal SKUs, preserving first appearance order."""
    result = {}
    for sku, units in rows:
        key = normalize(sku)
        result[key] = result.get(key, 0) + units
    return result
