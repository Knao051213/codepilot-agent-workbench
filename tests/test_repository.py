import asyncio
import json
import os
import sys
import threading

import httpx
import pytest

from codepilot import pipeline, studio, web
from codepilot.benchmark import TASKS
from codepilot.cases import ROOT
from codepilot.repository import Edit, Index, apply_edits, check_snapshot, read_repo
from codepilot.sandbox import docker_env, validate


@pytest.mark.parametrize(
    "path",
    [
        "/etc/file.py",
        "../main.py",
        "a/../../main.py",
        "C:/a.py",
        r"..\abc.py",
        "AUX.py",
        "a/.hidden/x.py",
        "app.js",
    ],
)
def test_path_rules(path):
    with pytest.raises(ValueError):
        check_snapshot({path: "pass"})


def test_private_data():
    for text in ("api_key='example-secret-value'", "z" * 128001):
        with pytest.raises(ValueError):
            check_snapshot({"x.py": text})
    assert "DEEPSEEK_API_KEY" not in docker_env()


def test_edit_is_atomic():
    files = {"foo.py": "def add():\n    return 2\n", "tests/check.py": "pass\n"}
    op = Edit(path="foo.py", old="return 2", new="x = 5\n    return x")
    for bad in [
        Edit(path="tests/check.py", old="pass", new="x=1"),
        Edit(path="foo.py", old="absent", new="x"),
        Edit(path="foo.py", old="add", new=")"),
        Edit(path="foo.py", old=" ", new="x"),
    ]:
        with pytest.raises(ValueError):
            apply_edits(files, [op, bad])
        assert "return 2" in files["foo.py"]
    result, patch = apply_edits(files, [op])
    assert "return x" in result["foo.py"] and "+++ b/foo.py" in patch


def test_retrieval():
    ix = Index(read_repo(ROOT / "demo_rag"))
    assert ix.find("def reindex")[0]["symbol"] == "reindex"
    assert ix.find("") == []
    assert (
        Index({"a.py": "def unfinished("}).find("unfinished")[0]["symbol"] == "module"
    )


class FakeModel:
    def __init__(self, review=False):
        self.turns = self.tokens = 0
        self.review = review
        self.feedback = []

    def ask(self, messages, tools):
        self.turns += 1
        self.tokens += 100
        assert "holdout-secret" not in str(messages)
        if tools[0]["function"]["name"] == "verdict":
            assert len(messages) == 2
            name = "verdict"
            payload = {"approve": self.review, "comment": "check boundary case"}
            self.review = True
        else:
            self.feedback.append(messages[-1]["content"])
            name = "submit_patch"
            payload = {
                "summary": "change value",
                "edits": [{"path": "x.py", "old": "x = 1", "new": "x = 2"}],
            }
        return [
            {
                "id": str(self.turns),
                "function": {"name": name, "arguments": json.dumps(payload)},
            }
        ]


def runner(files):
    passed = int(files["x.py"] == "x = 2")
    return {
        "ok": bool(passed),
        "total": 1,
        "passed": passed,
        "output": "passed" if passed else "assert x == 2",
    }


def solve(tmp, model, **kwargs):
    return pipeline.run_project(
        {"x.py": "x = 1"},
        "value should be 2",
        directory=tmp,
        client=model,
        runner=kwargs.pop("runner", runner),
        **kwargs,
    )


def test_rejected_review_causes_revision(tmp_path):
    client = FakeModel()
    result = solve(tmp_path, client, extra="holdout-secret")
    assert result["turns"] == 4 and result["attempts"] == 2
    assert "check boundary case" in client.feedback[-1]
    assert (tmp_path / result["id"] / "fix.patch").exists()


def test_failed_grade_cannot_export(tmp_path):
    def grade(files):
        if "tests/test_holdout.py" in files:
            return {"ok": False, "total": 2, "passed": 1, "output": "holdout-secret"}
        return runner(files)

    result = solve(tmp_path, FakeModel(True), extra="holdout-secret", runner=grade)
    assert result["status"] == "failed_grade"
    assert not list(tmp_path.rglob("*.patch"))
    assert "holdout-secret" not in next(tmp_path.rglob("trace.jsonl")).read_text(
        encoding="utf8"
    )


def test_max_attempts(tmp_path):
    model = FakeModel()
    result = solve(tmp_path, model, runner=lambda _: runner({"x.py": "wrong"}))
    assert result["attempts"] == 3 and result["status"] == "rejected"
    assert "assert x == 2" in model.feedback[-1]


def test_cancel_and_no_bug(tmp_path):
    stop = threading.Event()
    stop.set()
    assert solve(tmp_path, FakeModel(), cancel=stop)["status"] == "cancelled"
    result = solve(tmp_path, FakeModel(), runner=lambda _: runner({"x.py": "x = 2"}))
    assert result["turns"] == 0 and result["status"] == "already_passed"


@pytest.mark.parametrize("task", list(TASKS))
def test_replay_evidence(task):
    project = TASKS[task].project()
    assert "tests/test_holdout.py" not in project
    for variant in ("once", "agent", "team"):
        events = [
            json.loads(s)
            for s in (ROOT / "study" / f"{task}-{variant}.jsonl")
            .read_text(encoding="utf8")
            .splitlines()
        ]
        assert events[0]["data"]["issue"] == TASKS[task].issue
        assert events[-1]["data"]["status"] == "passed"
        assert events[-2]["data"]["holdout"]
        assert any(e["kind"] == "review" for e in events) == (variant == "team")


def test_web_api(monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)

    def demo(*args, **kw):
        kw["emit"]({"kind": "finish", "data": {"status": "demo"}})

    monkeypatch.setattr(studio, "run_project", demo)

    async def exercise():
        url = "http://127.0.0.1:8766"
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=web.app), base_url=url
        ) as session:
            records = (await session.get("/api/studio")).json()
            assert len(records["scores"]) == 30 and not records["flash"]
            data = {"task": "invoice", "issue": "charge", "consent": True}
            assert (await session.post("/api/search", json=data)).json()["hits"]
            headers = {"origin": url, "x-codepilot": "lab"}
            assert (
                await session.post("/api/repair", json=data, headers=headers)
            ).status_code == 409
            headers["x-flash-key"] = "example-value"
            for overrides in [
                {"origin": "https://unrelated.test"},
                {"x-codepilot": "bad"},
            ]:
                assert (
                    await session.post(
                        "/api/repair", json=data, headers={**headers, **overrides}
                    )
                ).status_code == 403
            output = await session.post("/api/repair", json=data, headers=headers)
            assert (
                "example-value" not in output.text and output.json()["kind"] == "finish"
            )

    asyncio.run(exercise())


@pytest.mark.skipif(not os.getenv("CP_DOCKER_TEST"), reason="opt in to Docker tests")
def test_docker():
    code = """import os
from pathlib import Path
def test_runtime():
    assert os.geteuid()!=0
    assert 'DEEPSEEK_API_KEY' not in os.environ
    assert os.statvfs('/project').f_flag & os.ST_RDONLY
    assert not Path('/var/run/docker.sock').exists()
    assert list(Path('/sys/class/net').iterdir()) == [Path('/sys/class/net/lo')]
"""
    result = validate({"test_runtime.py": code})
    assert result["ok"], result
    assert not validate(TASKS["invoice"].project())["ok"]


@pytest.mark.skipif(not os.getenv("CP_MCP_TEST"), reason="opt in to MCP test")
def test_mcp_over_stdio():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def exercise():
        params = StdioServerParameters(
            command=sys.executable, args=["-m", "codepilot", "mcp", "demo"]
        )
        async with stdio_client(params) as streams, ClientSession(*streams) as session:
            await session.initialize()
            assert {t.name for t in (await session.list_tools()).tools} == {
                "list_files",
                "read_lines",
                "search_code",
            }
            result = await session.call_tool("search_code", {"query": "group_lines"})
            assert not result.isError and "shop/labels.py" in str(result)
            result = await session.call_tool(
                "read_lines", {"path": "../pyproject.toml"}
            )
            assert result.isError

    asyncio.run(exercise())
