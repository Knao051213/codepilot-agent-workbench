from pagination import has_next


def show_next_button(page: int, total: int) -> bool:
    return has_next(page, 10, total)
