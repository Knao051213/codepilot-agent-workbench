from shop.labels import normalize
from shop.invoice import charge
from shop.events import recent
from shop.money import cents
from shop.discount import discount
from shop.ranges import merge


def test_order_basics():
    assert normalize(" tea ") == "TEA"
    assert charge([("A", 1)], {"A": 4}) == 4
    assert charge([], {}) == 0


def test_other_operations():
    assert recent([], 1) == []
    assert cents("0.00") == 0
    assert discount(4, {}) == 0
    assert merge([]) == []
