"""Streaming UI API. Runs in a single local process. No arbitrary filesystem reads."""

import json
import os
import queue
import threading
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from .benchmark import TASKS
from .cases import ROOT
from .pipeline import Client, run_project
from .repository import SECRET, Index, check_snapshot

router = APIRouter()
lock = threading.Lock()
HISTORY = ROOT / "study"
NAMES = {"once", "team", "agent"}


@router.get("/")
def page():
    return FileResponse(
        ROOT / "codepilot" / "studio.html",
        headers={"Cache-Control": "no-store", "X-Frame-Options": "DENY"},
    )


@router.get("/api/studio")
def info():
    scores = HISTORY / "scores.json"
    return {
        "tasks": {
            key: {"title": t.title, "issue": t.issue} for key, t in TASKS.items()
        },
        "scores": json.loads(scores.read_text(encoding="utf8"))
        if scores.exists()
        else [],
        "flash": bool(os.getenv("DEEPSEEK_API_KEY", "").strip()),
    }


@router.get("/api/study/{task}/{variant}")
def study(task: str, variant: str):
    if task not in TASKS or variant not in NAMES:
        raise HTTPException(404, "没有此任务")
    trace = HISTORY / f"{task}-{variant}.jsonl"
    return {
        "files": TASKS[task].project(),
        "trace": [
            json.loads(line) for line in trace.read_text(encoding="utf8").splitlines()
        ]
        if trace.exists()
        else [],
    }


class Project(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task: str = ""
    issue: str = Field(min_length=1, max_length=2000)
    variant: Literal["once", "agent", "team"] = "team"
    files: dict[str, str] = Field(default_factory=dict, max_length=400)
    consent: bool = False


def project(body):
    if SECRET.search(body.issue):
        raise HTTPException(422, "描述中可能包含凭据")
    if body.task:
        if body.task not in TASKS or body.files:
            raise HTTPException(400, "样例名无效")
        t = TASKS[body.task]
        return t.project(), t.private
    try:
        return check_snapshot(body.files), ""
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@router.post("/api/search")
def search(body: Project):
    files, _ = project(body)
    try:
        ix = Index(files)
        return {"hits": ix.find(body.issue, 10), "chunks": len(ix.items)}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@router.post("/api/repair")
def repair(body: Project, request: Request):
    if (
        not body.consent
        or request.headers.get("x-codepilot") != "lab"
        or request.headers.get("origin") != f"http://{request.headers['host']}"
    ):
        raise HTTPException(403, "需要从本机页面明确发起运行")
    client = Client(request.headers.get("x-flash-key"))
    if not client.key:
        raise HTTPException(409, "运行 start.cmd 配置 DeepSeek 密钥后再试")
    files, extra = project(body)
    channel = queue.Queue()
    cancel = threading.Event()

    def job():
        try:
            run_project(
                files,
                body.issue,
                body.variant,
                extra=extra,
                emit=channel.put,
                cancel=cancel,
                client=client,
            )
        except (ValueError, OSError, RuntimeError, TypeError):
            channel.put(
                {
                    "kind": "error",
                    "data": {"message": "任务未完成，请检查项目大小和运行环境"},
                }
            )
        finally:
            channel.put(None)
            lock.release()

    def events():
        if not lock.acquire(blocking=False):
            yield (
                json.dumps(
                    {"kind": "error", "data": {"message": "已有任务运行中，请稍后再试"}}
                )
                + "\n"
            )
            return
        threading.Thread(target=job, daemon=True).start()
        try:
            while True:
                try:
                    item = channel.get(timeout=1)
                except queue.Empty:
                    yield "\n"
                    continue
                if item is None:
                    return
                yield json.dumps(item, ensure_ascii=False) + "\n"
        finally:
            cancel.set()

    return StreamingResponse(events(), media_type="application/x-ndjson")
