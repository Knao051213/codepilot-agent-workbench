"""Bounded Python snapshots, AST retrieval and exact-source edits."""

import ast
import difflib
import math
import os
import re
from collections import Counter
from pathlib import Path, PurePosixPath

import bm25s
from pydantic import BaseModel, ConfigDict, Field

SKIP = {
    "node_modules",
    "venv",
    "env",
    "dist",
    "build",
    "__pycache__",
    "site-packages",
    "runs",
}
SECRET = re.compile(
    r"(?i)\bsk-[a-z0-9_-]{16,}|-----BEGIN [\w ]*PRIVATE KEY-----|(?:api_key|password|secret_key)\s*=\s*['\"][^'\"]{8,}"
)
RESERVED = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", re.IGNORECASE)


def valid_path(path):
    parts = path.split("/")
    return (
        path.endswith(".py")
        and len(path) < 190
        and len(parts) <= 15
        and all(
            re.fullmatch(r"[\w][\w.\-]*", p)
            and not RESERVED.match(p)
            and not p.endswith(".")
            and p.lower() not in SKIP
            for p in parts
        )
    )


def protected(path):
    p = PurePosixPath(path.lower())
    return (
        bool({"test", "tests", "testing"} & set(p.parts))
        or p.name.startswith("test_")
        or p.name.endswith("_test.py")
        or p.name in {"conftest.py", "setup.py", "sitecustomize.py", "usercustomize.py"}
    )


def check_snapshot(files):
    if (
        not files
        or len(files) > 400
        or len({k.casefold() for k in files}) != len(files)
    ):
        raise ValueError("需提供 1 至 400 个无重名的 Python 文件")
    total = 0
    clean = {}
    for name, src in files.items():
        if not valid_path(name) or "\0" in src:
            raise ValueError("文件名不支持或文件包含二进制内容")
        size = len(src.encode("utf-8"))
        total += size
        if size > 128000 or total > 2000000:
            raise ValueError("每个文件上限 128 KB，项目上限 2 MB")
        if SECRET.search(src):
            raise ValueError(f"{name} 可能包含凭据，请移除后再试")
        clean[name] = src.replace("\r\n", "\n").replace("\r", "\n")
    return dict(sorted(clean.items()))


def read_repo(root):
    root = Path(root).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("请选择 Python 项目目录")
    contents = {}
    for folder, dirs, files in os.walk(root, followlinks=False):
        base = Path(folder)
        dirs[:] = [
            d
            for d in dirs
            if d.lower() not in SKIP
            and not d.startswith(".")
            and not (base / d).is_symlink()
            and (base / d).resolve() == base / d
        ]
        for name in sorted(files):
            path = base / name
            if (
                not name.endswith(".py")
                or path.is_symlink()
                or path.resolve() != path
                or not path.is_file()
            ):
                continue
            if len(contents) >= 400 or path.stat().st_size > 128000:
                raise ValueError("超出单文件或项目文件数限制")
            contents[path.relative_to(root).as_posix()] = path.read_text(
                encoding="utf-8"
            )
    return check_snapshot(contents)


def tokens(text):
    split = re.sub(r"([a-z])([A-Z])", r"\1 \2", text).lower()
    return re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]", split)


def grams(words):
    return Counter(
        w[i : i + 3]
        for word in words
        for w in ["^" + word + "$"]
        for i in range(len(w) - 2)
    )


def chunks(path, source):
    lines = source.splitlines()
    try:
        body = ast.parse(source).body
    except (SyntaxError, RecursionError, ValueError):
        body = []
    current = 1
    ranges = []
    for node in body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            start = min([node.lineno] + [d.lineno for d in node.decorator_list])
            if current < start:
                ranges.append((current, start - 1, "module"))
            ranges.append((start, node.end_lineno, node.name))
            current = node.end_lineno + 1
    ranges.append((current, len(lines), "module"))
    for lo, hi, symbol in ranges:
        for first in range(lo, hi + 1, 64):
            last = min(first + 63, hi)
            code = "\n".join(lines[first - 1 : last])
            if code.strip():
                yield {
                    "path": path,
                    "start": first,
                    "end": last,
                    "symbol": symbol,
                    "text": code[:3500],
                }


class Index:
    """BM25 + 字符三元组余弦 + 符号匹配。所有索引都在内存中。"""

    def __init__(self, files):
        self.items = [item for name, src in files.items() for item in chunks(name, src)]
        if not self.items or len(self.items) > 5000:
            raise ValueError("需要 1～5000 个非空代码片段")
        terms = [
            tokens(item["path"] + " " + item["symbol"] + " " + item["text"])
            or ["empty"]
            for item in self.items
        ]
        self.bm = bm25s.BM25()
        self.bm.index(terms, show_progress=False)
        self.vectors = [grams(row) for row in terms]
        self.norms = [
            math.sqrt(sum(v * v for v in vec.values())) or 1 for vec in self.vectors
        ]

    def find(self, query, k=5):
        words = tokens(query[:3000])
        if not words:
            return []
        lexical = self.bm.get_scores(words)
        scale = max(lexical) or 1
        query_vec = grams(words)
        norm = math.sqrt(sum(v * v for v in query_vec.values())) or 1
        scored = []
        for i, item in enumerate(self.items):
            sim = sum(v * self.vectors[i][g] for g, v in query_vec.items()) / (
                norm * self.norms[i]
            )
            exact = (
                item["symbol"] != "module" and item["symbol"].lower() in query.lower()
            )
            score = 0.58 * float(lexical[i] / scale) + 0.27 * sim + 0.15 * exact
            if score > 0:
                scored.append({**item, "score": round(score, 4)})
        return sorted(scored, key=lambda x: -x["score"])[: max(1, min(k, 12))]


class Edit(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    path: str
    old: str = Field(min_length=1, max_length=8000)
    new: str = Field(max_length=8000)


def apply_edits(files, edits):
    """事务式替换。同一文件内的操作按顺序匹配，失败则丢弃副本。"""
    if not 1 <= len(edits) <= 8:
        raise ValueError("一次提交 1～8 处替换")
    updated = dict(files)
    for op in edits:
        if op.path not in files or protected(op.path):
            raise ValueError(f"不可改动 {op.path}")
        if (
            not op.old.strip()
            or updated[op.path].count(op.old) != 1
            or op.old == op.new
        ):
            raise ValueError(f"{op.path} 的原文不唯一、与源码不一致或未产生改动")
        if SECRET.search(op.new) or "\r" in op.new:
            raise ValueError("替换文本不合法")
        updated[op.path] = updated[op.path].replace(op.old, op.new, 1)
    parts = []
    for path, src in updated.items():
        if src == files[path]:
            continue
        try:
            ast.parse(src)
        except (SyntaxError, ValueError, RecursionError) as exc:
            raise ValueError(f"{path} 修改后无法解析") from exc
        for line in difflib.unified_diff(
            files[path].splitlines(True), src.splitlines(True), "a/" + path, "b/" + path
        ):
            parts.append(
                line
                if line.endswith("\n")
                else line + "\n\\ No newline at end of file\n"
            )
    if not parts or len(parts) > 350:
        raise ValueError("请检查改动，补丁为空或超过 350 行")
    return updated, "".join(parts)
