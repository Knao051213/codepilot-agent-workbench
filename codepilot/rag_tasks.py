"""A second, separately maintained suite with boundary cases for retrieval software."""

from dataclasses import dataclass

from .cases import ROOT
from .repository import read_repo


@dataclass(frozen=True)
class RagFixture:
    title: str
    issue: str
    mutations: tuple
    public: str
    private: str

    def project(self):
        files = read_repo(ROOT / "demo_rag")
        for module, old, new in self.mutations:
            path = "rag/" + module + ".py"
            assert files[path].count(old) == 1
            files[path] = files[path].replace(old, new)
        files["tests/test_issue.py"] = self.public
        return files


RAG_TASKS = {
    "chunks": RagFixture(
        "重叠分块出现重复尾段",
        "滑窗切分任意序列，保留未满窗口的最后一段。窗口已经覆盖尾部就停止。拒绝非法 size 和 overlap。",
        (
            (
                "chunks",
                "if size <= 0 or overlap < 0 or overlap >= size:",
                "if size <= 0:",
            ),
            ("chunks", "        if end >= len(tokens):\n            break\n", ""),
        ),
        """from rag.chunks import windows
def test_last():
    assert windows('abcdef', 4, 2)==['abcd','cdef']
""",
        """import pytest
from rag.chunks import windows
def test_overlap():
    with pytest.raises(ValueError):
        windows('abc',3,-1)
    with pytest.raises(ValueError):
        windows([],3,5)
def test_partial():
    assert windows([1,2,3,4,5],4,2)==[[1,2,3,4],[3,4,5]]
""",
    ),
    "fusion": RagFixture(
        "多路检索融合偏差",
        "按倒数排名融合 RRF 排序。每路相同文档只计第一次，名次按原列表从 1 算。不压缩名次，平分时保留全局首次出现顺序。",
        (
            ("fusion", "        seen = set()\n", ""),
            ("fusion", "enumerate(ranking, 1)", "enumerate(ranking)"),
            (
                "fusion",
                "            if key in seen:\n                continue\n            seen.add(key)\n",
                "",
            ),
        ),
        """from rag.fusion import fuse
def test_double_count():
    assert fuse([['x','x','y'],['y']])==['y','x']
""",
        """from rag.fusion import fuse
def test_zero():
    assert fuse([['z','a'],['a','z']],k=0)==['z','a']
def test_rank():
    assert fuse([['b','a','a','c'],['c','b','a'],['c','a']], k=0)==['c','b','a']
""",
    ),
    "context": RagFixture(
        "上下文超预算",
        "按顺序拼接完整文本，去首尾空白，双换行分隔且计入字符预算。跳过放不下的片段，只有已经入选的相同文档同页才去重。不同页可同时入选。",
        (
            ("identity", 'chunk["id"], chunk["page"]', 'chunk["id"]'),
            ("context", "len(text) + (2 if chosen else 0)", "len(text)"),
            (
                "context",
                "if not text or key in seen or cost > budget:",
                "if cost > budget:\n            break\n        if not text or key in seen:",
            ),
        ),
        """from rag.context import pack
def item(page,text):
    return dict(id=1,page=page,text=text)
def test_pages():
    assert pack([item(1," a "),item(2,"b")],4)=="a\\n\\nb"
def test_skip():
    assert pack([item(1,'long'),item(1,'ab')],2)=='ab'
""",
        """from rag.context import pack
def test_budget():
    chunks=[dict(id=i,page=i,text='xy') for i in (1,2)]
    assert pack(chunks,5)=='xy'
def test_duplicates():
    chunks=[dict(id=3,page=i,text='xy') for i in (1,1,2)]
    assert pack(chunks,100)=='xy\\n\\nxy'
""",
    ),
    "cache": RagFixture(
        "查询缓存错误淘汰",
        "QueryCache 采用 LRU。命中和覆盖要刷新最近使用顺序；到达过期时刻即失效，写入先清理过期项再按容量淘汰，TTL 不因读取续期。",
        (
            (
                "cache",
                "        self.entries.move_to_end(query)\n        for key, (_, deadline) in list(self.entries.items()):\n            if deadline <= now:\n                del self.entries[key]\n",
                "",
            ),
            ("cache", "if end <= now:", "if end < now:"),
            (
                "cache",
                "        self.entries.move_to_end(query)\n        return value",
                "        return value",
            ),
        ),
        """from rag.cache import QueryCache
def test_recency():
    c=QueryCache(2)
    c.put("a",1,0,10)
    c.put("b",2,1,12)
    assert c.get("a",2)==1
    c.put("c",3,3,9)
    assert c.get("a",4)==1
def test_expiry():
    c=QueryCache(2)
    c.put("a",1,0,10)
    assert c.get("a",10) is None
""",
        """from rag.cache import QueryCache
def test_write():
    c=QueryCache(2)
    c.put("a",1,0,40)
    c.put("b",2,1,2)
    c.put("c",3,3,7)
    assert c.get("a",5)==1
def test_overwrite():
    c=QueryCache(2)
    for k in "abac":
        c.put(k,k,0,8)
    assert c.get("b",1) is None
    assert c.get("a",8) is None
""",
    ),
    "citations": RagFixture(
        "引用重编号错位",
        "reindex 按首次出现顺序将合法的方括号数字引用从 1 起重新编号，同时返回使用的来源列表。重复编号复用同一新编号，不合法的数字编号保留原文，别改写普通数字。",
        (
            (
                "citations",
                "        if index < 1 or index > len(sources):\n            return match[0]\n",
                "",
            ),
            ("citations", "if index not in mapping:", "if index:"),
            ("citations", "for i in mapping]", "for i in sorted(mapping)]"),
        ),
        """from rag.citations import reindex
def test_order():
    assert reindex("[2] [1] [2]",["A","B"])==("[1] [2] [1]",["B","A"])
""",
        """from rag.citations import reindex
def test_ignored():
    assert reindex("8 [0][99][1]",["A"])==("8 [0][99][1]",["A"])
def test_multi():
    sources=list(range(15))
    assert reindex("[11]-[1]-[11]",sources)==("[1]-[2]-[1]",[10,0])
""",
    ),
}
