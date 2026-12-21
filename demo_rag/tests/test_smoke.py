from rag.context import pack
from rag.citations import reindex
from rag.fusion import fuse
from rag.chunks import windows


def test_basics():
    assert windows([]) == []
    assert fuse([]) == []
    assert pack([], 0) == ""
    assert reindex("", []) == ("", [])
