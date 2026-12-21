"""Replay a recorded patch in a fresh directory, then regrade with Docker. No model calls."""

import json
import subprocess
import tempfile
from pathlib import Path

from .benchmark import TASKS
from .cases import ROOT
from .repository import protected, read_repo
from .sandbox import docker_env, validate


def verify(task, variant):
    sample = TASKS[task]
    original = sample.project()
    trace = ROOT / "study" / f"{task}-{variant}.jsonl"
    events = [
        json.loads(line) for line in trace.read_text(encoding="utf8").splitlines()
    ]
    if events[-1]["data"]["status"] != "passed":
        raise ValueError("该记录没有通过验收的补丁")
    diff = next(e["data"]["diff"] for e in reversed(events) if e["kind"] == "proposal")
    with tempfile.TemporaryDirectory(prefix="cp-replay-") as temp:
        for path, source in original.items():
            target = Path(temp, path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(source, encoding="utf8", newline="\n")
        for flags in (["--check"], []):
            proc = subprocess.run(
                ["git", "apply", *flags, "-"],
                input=diff.encode("utf8"),
                cwd=temp,
                env=docker_env(),
                capture_output=True,
                timeout=10,
                check=False,
            )
            if proc.returncode:
                raise ValueError("补丁与原始样例不匹配")
        candidate = read_repo(temp)
    if set(original) != set(candidate) or any(
        protected(path) and src != candidate[path] for path, src in original.items()
    ):
        raise ValueError("文件清单或测试被改动")
    result = validate({**candidate, "tests/test_holdout.py": sample.private})
    evidence = next(e["data"] for e in events if e["kind"] == "grade")
    return result["ok"] and result["passed"] == evidence["total"]
