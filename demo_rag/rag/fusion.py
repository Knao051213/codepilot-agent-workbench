def fuse(runs, k=60):
    """Rank document ids by reciprocal rank fusion."""
    totals = {}
    for ranking in runs:
        seen = set()
        for rank, key in enumerate(ranking, 1):
            if key in seen:
                continue
            seen.add(key)
            totals[key] = totals.get(key, 0.0) + 1 / (rank + k)
    return sorted(totals, key=totals.get, reverse=True)
