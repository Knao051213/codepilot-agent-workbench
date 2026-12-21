def recent(events, limit):
    """Most recent distinct order IDs first. A nonpositive limit yields no rows."""
    if limit <= 0:
        return []
    keys = list(dict.fromkeys(reversed(events)))
    return keys[:limit]
