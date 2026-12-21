"""受控工具。模型只能选一个已列出的运算符替换，不能提交脚本。"""

import ast
import difflib
import io
import os
import re
import subprocess
import sys
import tempfile
import tokenize
from pathlib import Path

from .cases import CASES, sources

SWAPS = {
    "<=": ("<", ">", ">=", "=="),
    ">=": (">", "<", "<=", "=="),
    ">": (">=", "<", "<=", "=="),
    "<": ("<=", ">", ">=", "=="),
    "+": ("-", "*"),
    "-": ("+", "*"),
    "*": ("+", "-"),
}


def options(files):
    """从分词结果生成候选，跳过注释和字符串。"""
    out = []
    for name, source in files.items():
        for tok in tokenize.generate_tokens(io.StringIO(source).readline):
            if tok.type != tokenize.OP or tok.string not in SWAPS:
                continue
            line, column = tok.start
            for replacement in SWAPS[tok.string]:
                out.append(
                    {
                        "id": len(out) + 1,
                        "file": name,
                        "line": line,
                        "column": column,
                        "old": tok.string,
                        "new": replacement,
                    }
                )
    return out


def patched(files, choice):
    old = files[choice["file"]].splitlines(keepends=True)
    i, col = choice["line"] - 1, choice["column"]
    old[i] = old[i][:col] + choice["new"] + old[i][col + len(choice["old"]) :]
    return {**files, choice["file"]: "".join(old)}


def diff(files, updated):
    return "".join(
        "".join(
            difflib.unified_diff(
                text.splitlines(True),
                updated[name].splitlines(True),
                "a/" + name,
                "b/" + name,
            )
        )
        for name, text in files.items()
        if updated[name] != text
    )


def test_copy(case, files, extra=()):
    """仅用于本项目维护的可信样例。每次使用新目录与最小子进程环境。"""
    checks = case.checks + extra
    tests = [f"from {case.module} import {case.function}\n"]
    for i, (args, expected) in enumerate(checks):
        op = "is" if isinstance(expected, bool) else "=="
        tests.append(
            f"def test_case_{i}():\n    assert {case.function}{args!r} {op} {expected!r}\n"
        )
    env = {
        k: os.environ[k]
        for k in ("SystemRoot", "WINDIR", "SYSTEMROOT", "PATH", "TEMP", "TMP")
        if k in os.environ
    }
    env.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTHONIOENCODING="utf-8")
    with tempfile.TemporaryDirectory(prefix="cp-test-") as folder:
        for name, content in {**files, "test_issue.py": "\n".join(tests)}.items():
            Path(folder, name).write_text(content, encoding="utf-8")
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "--color=no",
                "--tb=short",
                "-p",
                "no:cacheprovider",
                "test_issue.py",
            ],
            cwd=folder,
            check=False,
            env=env,
            capture_output=True,
            timeout=15,
            encoding="utf8",
            errors="replace",
        )
    if result.returncode not in (0, 1):
        raise RuntimeError("pytest 运行异常，请检查安装环境和项目样例")
    match = re.search(r"(\d+) passed", result.stdout)
    passed = int(match[1]) if match else 0
    return {
        "ok": result.returncode == 0 and passed == len(checks),
        "passed": passed,
        "total": len(checks),
        "output": result.stdout.strip()[-1400:],
    }


class Workspace:
    def __init__(self, key):
        self.case = CASES[key]
        self.files = sources(key)
        self.choices = options(self.files)
        self.tried = set()
        self.winner = None

    def invoke(self, name, args):
        if not isinstance(args, dict):
            raise TypeError("参数必须是对象")
        if name == "list_files" and not args:
            return {"files": list(self.files)}
        if name == "read_file" and set(args) == {"file"}:
            file = args["file"]
            if not isinstance(file, str) or file not in self.files:
                raise ValueError("只允许读取本题清单里的源码")
            return {"file": file, "code": self.files[file]}
        if name == "search_code" and set(args) == {"query"}:
            q = args["query"]
            if not isinstance(q, str) or not 0 < len(q) <= 100:
                raise ValueError("请输入 1～100 个字符")
            return {
                "matches": [
                    f"{n}:{i} {s}"
                    for n, body in self.files.items()
                    for i, s in enumerate(body.splitlines(), 1)
                    if q in s
                ][:20]
            }
        if name == "list_functions" and not args:
            return {
                "functions": [
                    {"file": n, "name": f.name, "start": f.lineno, "end": f.end_lineno}
                    for n, body in self.files.items()
                    for f in ast.walk(ast.parse(body))
                    if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))
                ]
            }
        if name == "list_edits" and not args:
            return {"choices": [c for c in self.choices if c["id"] not in self.tried]}
        if name == "try_edit" and set(args) == {"id"}:
            num = args["id"]
            if (
                type(num) is not int
                or not 1 <= num <= len(self.choices)
                or num in self.tried
            ):
                raise ValueError("候选编号无效或已经试过")
            self.tried.add(num)
            update = patched(self.files, self.choices[num - 1])
            result = test_copy(self.case, update)
            if result["ok"]:
                self.winner = num
            return {"diff": diff(self.files, update), **result}
        raise ValueError("未知工具或参数不正确")
