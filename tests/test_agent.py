import json

import httpx
import pytest

from codepilot import agent
from codepilot.cases import sources
from codepilot.model import Flash
from codepilot.tools import Workspace


@pytest.mark.parametrize(
    "case,expected,total",
    [
        ("pages", "page * page_size < total", 6),
        ("shipping", "amount >= threshold", 7),
        ("stock", "in_stock - sold", 6),
    ],
)
def test_offline_fix(tmp_path, case, expected, total):
    original = sources(case)
    events = list(agent.run(case, directory=tmp_path))
    assert sources(case) == original
    assert not events[1]["data"]["ok"]
    assert events[-2]["data"] == {"ok": True, "passed": total, "total": total}
    assert events[-1]["data"]["status"] == "passed"
    folder = tmp_path / events[0]["data"]["id"]
    assert expected in (folder / "fix.patch").read_text()
    assert [
        json.loads(s)
        for s in (folder / "trace.jsonl").read_text(encoding="utf-8").splitlines()
    ] == events
    if case == "pages":
        edits = [
            e["data"]["result"]["ok"]
            for e in events
            if e["data"].get("name") == "try_edit"
        ]
        assert edits == [False, False, True]


@pytest.mark.parametrize(
    "tool,args",
    [
        ("read_file", {"file": "../grading.py"}),
        ("read_file", {"file": "C:/Windows/win.ini"}),
        ("try_edit", {"id": True}),
        ("try_edit", {"id": -1}),
        ("try_edit", {"id": 1, "command": "extra"}),
        ("run_shell", {}),
        ("list_files", None),
        ("search_code", {"query": ""}),
    ],
)
def test_invalid_tools(tool, args):
    with pytest.raises((ValueError, TypeError)):
        Workspace("pages").invoke(tool, args)


def test_ast_and_search():
    w = Workspace("pages")
    assert w.invoke("list_files", {})["files"] == ["orders.py", "pagination.py"]
    assert len(w.invoke("search_code", {"query": "has_next"})["matches"]) == 3
    functions = w.invoke("list_functions", {})["functions"]
    assert functions[-1]["name"] == "has_next"
    assert functions[-1]["end"] == 3


def test_step_limit(tmp_path):
    events = list(agent.run("pages", directory=tmp_path, limit=1))
    assert events[-1]["data"]["status"] == "limit"
    assert not list(tmp_path.rglob("*.patch"))


def test_mock_flash_retries_after_test_failure(monkeypatch, tmp_path):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "mock-secret")
    attempts = iter([1, 3])

    def chat(request):
        payload = json.loads(request.content)
        assert payload["model"] == "deepseek-flash"
        assert request.headers["Authorization"] == "Bearer mock-secret"
        assert "mock-secret" not in request.content.decode()
        n = next(attempts)
        if n == 3:
            last = payload["messages"][-1]
            assert last["role"] == "tool" and not json.loads(last["content"])["ok"]
        call = {
            "id": str(n),
            "type": "function",
            "function": {"name": "try_edit", "arguments": json.dumps({"id": n})},
        }
        return httpx.Response(
            200,
            json={
                "usage": {"total_tokens": 42},
                "choices": [{"message": {"tool_calls": [call]}}],
            },
        )

    with httpx.Client(transport=httpx.MockTransport(chat)) as client:
        monkeypatch.setattr(agent, "Flash", lambda: Flash(client))
        events = list(agent.run("pages", "flash", tmp_path))
    assert events[-1]["data"]["status"] == "passed"
    assert events[-1]["tokens"] == 84
    assert "mock-secret" not in next(tmp_path.rglob("trace.jsonl")).read_text(
        encoding="utf8"
    )


def test_independent_grade_blocks_export(monkeypatch, tmp_path):
    monkeypatch.setitem(agent.EXTRA, "stock", (((3, 2), 999),))
    events = list(agent.run("stock", directory=tmp_path))
    assert events[-1]["data"] == {"status": "rejected", "diff": ""}
    assert not list(tmp_path.rglob("*.patch"))


def test_no_key(monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="DEEPSEEK_API_KEY"):
        Flash()


def test_repeated_action_stops(monkeypatch, tmp_path):
    def repeat(self):
        return [("repeat", "list_files", "{}")]

    monkeypatch.setattr(agent.Baseline, "decide", repeat)
    events = list(agent.run("stock", directory=tmp_path))
    assert events[-1]["data"]["status"] == "repeated"
    assert len([e for e in events if e["kind"] == "tool"]) == 2


def test_api_errors_do_not_expose_request(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "mock-secret")
    with (
        httpx.Client(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(401, text="mock-secret")
            )
        ) as client,
        pytest.raises(RuntimeError, match="401") as err,
    ):
        Flash(client).decide()
    assert "mock-secret" not in str(err.value)


def test_no_key_in_subprocess(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "mock-secret")
    original = agent.subprocess.run

    def check(*args, **kwargs):
        assert "DEEPSEEK_API_KEY" not in kwargs["env"]
        return original(*args, **kwargs)

    monkeypatch.setattr(agent.subprocess, "run", check)
    w = Workspace("pages")
    assert not agent.test_copy(w.case, w.files)["ok"]
