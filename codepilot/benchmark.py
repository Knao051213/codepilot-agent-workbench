"""Fixtures use the same clean shop with independent mutations and holdout cases."""

import json
from dataclasses import dataclass
from pathlib import Path

from .cases import ROOT
from .rag_tasks import RAG_TASKS
from .repository import read_repo


@dataclass(frozen=True)
class Fixture:
    title: str
    issue: str
    mutations: tuple
    public: str
    private: str

    def project(self):
        files = read_repo(ROOT / "demo")
        for file, old, broken in self.mutations:
            key = "shop/" + file + ".py"
            if files[key].count(old) != 1:
                raise ValueError("样例与变异规则不一致")
            files[key] = files[key].replace(old, broken)
        files["tests/test_issue.py"] = self.public
        return files


TASKS = {
    "invoice": Fixture(
        "重复商品结算错误",
        "订单行中的 SKU 应忽略大小写及首尾空格。同一 SKU 的数量累加后按目录单价结算。请同时修复分组和价格匹配。",
        (
            ("labels", "result.get(key, 0) + units", "units"),
            (
                "invoice",
                "{normalize(sku): price for sku, price in catalog.items()}",
                "dict(catalog)",
            ),
        ),
        """from shop.invoice import charge
from shop.labels import group_lines

def test_group():
    assert group_lines([("Tea",2), (" tea ",3)]) == {"TEA":5}

def test_charge():
    assert charge([("Milk",2)], {" milk":15}) == 30
""",
        """from shop.invoice import charge
from shop.labels import group_lines
def test_mix():
    assert charge([(" a",3),("B",2),("A",1)],{"a ":5,"b":7}) == 34
def test_order():
    assert list(group_lines([("y",2),("x",1),("Y",1)]).items()) == [("Y",3),("X",1)]
""",
    ),
    "events": Fixture(
        "最近订单重复",
        "最近订单列表按最新出现的顺序去重后取前 N 个。N 小于等于零时返回空列表。",
        (
            (
                "events",
                "if limit <= 0:\n        return []\n    keys = list(dict.fromkeys(reversed(events)))",
                "keys = list(reversed(events))",
            ),
        ),
        """from shop.events import recent
def test_unique():
    assert recent([3,1,2,2],2)==[2,1]
def test_nonpositive():
    assert recent([1,2],-1)==[]
""",
        """from shop.events import recent
def test_interleaved():
    assert recent(["b","a","x","a"],10)==["a","x","b"]
def test_zero():
    assert recent([2,3],0)==[]
""",
    ),
    "money": Fixture(
        "金额舍入偏差",
        "用十进制字符串换算整数分，恰好半分时向远离 0 的方向舍入，包括退款负金额。",
        (
            (
                "money",
                'amount = Decimal(text) * 100\n    return int(amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP))',
                "return round(float(text) * 100)",
            ),
        ),
        """from shop.money import cents
def test_half():
    assert cents("1.005")==101
""",
        """from shop.money import cents
def test_refund():
    assert cents("-2.675")==-268
def test_precision():
    assert cents("1234567890123456.795")==123456789012345680
""",
    ),
    "discount": Fixture(
        "折扣档位错选",
        "折扣按不超过金额的最高门槛计算，不能依赖字典顺序。返回整分并向下取整。",
        (
            ("discount", "amount >= t", "amount > t"),
            ("discount", "rates[max(thresholds)]", "rates[thresholds[0]]"),
        ),
        """from shop.discount import discount
def test_threshold():
    assert discount(200,{100:4,200:9})==18
""",
        """from shop.discount import discount
def test_unordered():
    assert discount(355,{100:4,300:12,200:9})==42
def test_below():
    assert discount(5,{50:10})==0
""",
    ),
    "ranges": Fixture(
        "配送时段合并",
        "将无序配送区间按起点排序合并，重叠或首尾接触时要合并。内嵌区间不能缩短外层区间。",
        (
            ("ranges", "sorted(windows)", "windows"),
            ("ranges", "lo <= result", "lo < result"),
            ("ranges", "max(end, hi)", "hi"),
        ),
        """from shop.ranges import merge
def test_adjacent():
    assert merge([(1,3),(3,5)])==[(1,5)]
def test_unsorted():
    assert merge([(5,8),(1,3)])==[(1,3),(5,8)]
""",
        """from shop.ranges import merge
def test_nested():
    assert merge([(2,3),(1,8),(7,10)])==[(1,10)]
def test_chain():
    assert merge([(3,5),(10,12),(8,10),(2,3)])==[(2,5),(8,12)]
""",
    ),
}


TASKS.update(RAG_TASKS)


def execute_suite(keys, variants, directory):
    from .pipeline import run_project

    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    rows = []
    for key in keys:
        task = TASKS[key]
        for variant in variants:
            print(f"{key} / {variant}", flush=True)
            result = run_project(
                task.project(),
                task.issue,
                variant,
                extra=task.private,
                directory=directory,
            )
            row = {
                k: result[k]
                for k in ("id", "status", "turns", "tokens", "seconds", "attempts")
            }
            row.update(task=key, variant=variant)
            rows.append(row)
            (directory / "scores.json").write_text(
                json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf8"
            )
            print(row, flush=True)
    return rows
