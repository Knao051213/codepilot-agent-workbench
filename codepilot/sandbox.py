"""Run fixed pytest in a disposable, networkless Linux container."""

import os
import re
import shutil
import subprocess
import tempfile
import threading
import uuid
from pathlib import Path

from .repository import check_snapshot

IMAGE = "codepilot-pytest:1"


def docker_env():
    return {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in {
            "SYSTEMROOT",
            "WINDIR",
            "PATH",
            "USERPROFILE",
            "HOME",
            "TEMP",
            "TMP",
            "LOCALAPPDATA",
            "APPDATA",
            "PROGRAMDATA",
            "PROGRAMFILES",
        }
    }


def validate(files, timeout=35):
    files = check_snapshot(files)
    if not shutil.which("docker"):
        raise RuntimeError("请安装 Docker Desktop 并构建测试镜像")
    name = "cp-test-" + uuid.uuid4().hex
    with tempfile.TemporaryDirectory(prefix="codepilot-") as folder:
        for relative, source in files.items():
            path = Path(folder, relative)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(source, encoding="utf8", newline="\n")
            path.chmod(0o644)
        Path(folder).chmod(0o755)
        cmd = [
            "docker",
            "run",
            "--pull=never",
            "--rm",
            "--name",
            name,
            "--network=none",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--cpus=1",
            "--memory=384m",
            "--pids-limit=64",
            "--read-only",
            "--user=65534:65534",
            "--tmpfs=/tmp:rw,noexec,nosuid,size=64m",
            "--env",
            "PYTHONPATH=/project:/project/src",
            "--log-driver=none",
            "--mount",
            f"type=bind,source={folder},target=/project,readonly",
            IMAGE,
        ]
        tail = bytearray()
        with subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=docker_env(),
        ) as proc:

            def drain():
                for part in iter(lambda: proc.stdout.read(8192), b""):
                    tail.extend(part)
                    del tail[:-4096]

            reader = threading.Thread(target=drain, daemon=True)
            reader.start()
            try:
                proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired as exc:
                proc.kill()
                subprocess.run(
                    ["docker", "rm", "-f", name],
                    env=docker_env(),
                    timeout=10,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )
                raise RuntimeError("隔离测试超时，已请求移除本次容器") from exc
            finally:
                reader.join(timeout=3)
            output = tail.decode("utf8", "replace").strip()
    if proc.returncode in (125, 126, 127):
        raise RuntimeError(
            "无法启动隔离测试，请检查 Docker，执行 docker build -t codepilot-pytest:1 sandbox"
        )
    if proc.returncode not in (0, 1):
        raise RuntimeError(
            f"pytest 未能完成，退出码 {proc.returncode}。检查依赖、测试收集和容器资源。{output[-450:]}"
        )
    summary = output.splitlines()[-1] if output else ""
    counts = {
        kind: int(n)
        for n, kind in re.findall(
            r"(\d+) (passed|failed|errors?|skipped|xfailed|xpassed)", summary
        )
    }
    passed = counts.get("passed", 0)
    if not counts:
        raise RuntimeError("缺少可解析的 pytest 结果")
    return {
        "passed": passed,
        "required": passed + counts.get("failed", 0),
        "total": sum(counts.values()),
        "ok": proc.returncode == 0 and passed > 0,
        "output": output[-2400:],
    }
