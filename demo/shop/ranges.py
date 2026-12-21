def merge(windows):
    """Return sorted disjoint spans. Overlap or touching endpoints are merged."""
    result = []
    for lo, hi in sorted(windows):
        if result and lo <= result[-1][1]:
            start, end = result[-1]
            result[-1] = (start, max(end, hi))
        else:
            result.append((lo, hi))
    return result
