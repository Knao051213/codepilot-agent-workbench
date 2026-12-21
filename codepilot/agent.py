"""一次执行就是一串事件。终端、Web 和回放都使用这份记录。"""

import json
import subprocess
import time
import uuid
from pathlib import Path

from .cases import ROOT
from .grading import EXTRA
from .model import Baseline, Flash, dumps
from .tools import Workspace, diff, patched, test_copy


def loop(key, policy, limit=10):
    w = Workspace(key)
    initial = test_copy(w.case, w.files)
    yield "baseline", initial
    if initial["ok"]:
        return "already_passed", ""
    policy.start(w.case.issue, initial)
    steps = 0
    seen = {}
    while steps < limit and len(w.tried) < 4:
        calls = policy.decide()
        if not calls:
            return "no_action", ""
        for call_id, name, raw in calls:
            steps += 1
            args = {}
            try:
                args = json.loads(raw)
                signature = (name, json.dumps(args, sort_keys=True))
                seen[signature] = seen.get(signature, 0) + 1
                if seen[signature] > 2:
                    return "repeated", ""
                observation = w.invoke(name, args)
            except (ValueError, TypeError) as exc:
                observation = {"error": str(exc)[:180]}
            policy.observe(call_id, observation)
            yield "tool", {"name": name, "args": args, "result": observation}
            if w.winner:
                # 从原始源码重新构造候选。验收结果不会反馈给模型。
                update = patched(w.files, w.choices[w.winner - 1])
                final = test_copy(w.case, update, EXTRA[key])
                yield "grade", {k: final[k] for k in ("ok", "passed", "total")}
                if final["ok"]:
                    return "passed", diff(w.files, update)
                return "rejected", ""
            if steps >= limit or len(w.tried) >= 4:
                break
    return "limit", ""


def run(key, mode="offline", directory=ROOT / "runs", limit=10):
    started = time.monotonic()
    run_id = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:8]
    folder = Path(directory) / run_id
    folder.mkdir(parents=True)
    policy = {"offline": Baseline, "flash": Flash}[mode]()
    events = loop(key, policy, limit)
    with (folder / "trace.jsonl").open("w", encoding="utf-8") as stream:

        def record(kind, data):
            event = {
                "kind": kind,
                "data": data,
                "seconds": round(time.monotonic() - started, 2),
                "turns": policy.turns,
                "tokens": policy.tokens,
            }
            stream.write(dumps(event) + "\n")
            stream.flush()
            return event

        yield record("start", {"id": run_id, "case": key, "model": policy.name})
        try:
            while True:
                kind, data = next(events)
                yield record(kind, data)
        except StopIteration as stop:
            status, patch = stop.value
        except (RuntimeError, subprocess.TimeoutExpired) as exc:
            yield record(
                "error",
                {"message": str(exc) if isinstance(exc, RuntimeError) else "测试超时"},
            )
            status, patch = "error", ""
        if patch:
            (folder / "fix.patch").write_text(patch, encoding="utf-8", newline="\n")
        yield record("finish", {"status": status, "diff": patch})
