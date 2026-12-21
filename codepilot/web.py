"""Loopback-only FastAPI demo. The browser never receives the API key."""

import json
import os
import threading
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .agent import run
from .cases import CASES, ROOT, sources
from .model import dumps
from .studio import router

app = FastAPI(title="CodePilot Lab", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
)
busy = threading.Lock()
app.include_router(router)


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case: Literal["pages", "shipping", "stock"]
    mode: Literal["flash", "offline"]


@app.get("/lab")
def index():
    return FileResponse(
        ROOT / "codepilot" / "index.html", headers={"Cache-Control": "no-store"}
    )


@app.get("/api/lab")
def lab():
    cases = {}
    for key, c in CASES.items():
        replay = ROOT / "replays" / f"{key}.jsonl"
        cases[key] = {
            "title": c.title,
            "issue": c.issue,
            "file": c.file,
            "source": sources(key)[c.file],
            "replay": [
                json.loads(line)
                for line in replay.read_text(encoding="utf8").splitlines()
            ]
            if replay.exists()
            else [],
        }
    return {"cases": cases, "flash": bool(os.getenv("DEEPSEEK_API_KEY", "").strip())}


@app.post("/api/run")
def execute(cmd: Command, request: Request):
    if request.headers.get("x-codepilot") != "lab" or request.headers.get(
        "origin"
    ) not in (None, f"http://{request.headers['host']}"):
        raise HTTPException(403, "请从本机页面发起运行")
    if cmd.mode == "flash" and not os.getenv("DEEPSEEK_API_KEY", "").strip():
        raise HTTPException(409, "未配置 DeepSeek 密钥")

    def events():
        if not busy.acquire(blocking=False):
            yield (
                dumps(
                    {
                        "kind": "error",
                        "data": {"message": "已有任务正在运行，请稍后重试"},
                    }
                )
                + "\n"
            )
            return
        try:
            for item in run(cmd.case, cmd.mode):
                yield dumps(item) + "\n"
        finally:
            busy.release()

    return StreamingResponse(events(), media_type="application/x-ndjson")
