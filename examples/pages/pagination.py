def has_next(page: int, page_size: int, total: int) -> bool:
    """Return whether the next page contains any records."""
    return page * page_size <= total
