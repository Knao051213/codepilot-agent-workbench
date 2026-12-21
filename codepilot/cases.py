"""样例源码和公开测试可见。验收题由独立评分步骤加载。"""

from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Case:
    title: str
    issue: str
    module: str
    function: str
    checks: tuple

    @property
    def file(self):
        return self.module + ".py"


CASES = {
    "pages": Case(
        "订单翻页越界",
        "每页 10 条，共 20 条。第 2 页不应该再显示下一页，第 1 页仍需正常翻页。",
        "pagination",
        "has_next",
        (((1, 10, 20), True), ((2, 10, 20), False)),
    ),
    "shipping": Case(
        "满额免邮失效",
        "订单金额达到门槛就应该免邮，当前刚好满 99 元的订单仍需付邮费。",
        "shipping",
        "free_shipping",
        (((98, 99), False), ((99, 99), True), ((100, 99), True)),
    ),
    "stock": Case(
        "发货后库存异常",
        "发货后可用库存应扣除售出数量。原有 10 件，售出 3 件后应剩 7 件。",
        "stock",
        "remaining",
        (((10, 3), 7), ((6, 0), 6)),
    ),
}


def sources(key):
    folder = ROOT / "examples" / key
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(folder.glob("*.py"))}
