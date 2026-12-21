"""Command-line entry points for repository workflows."""

import argparse
import json
import os
from datetime import datetime
from pathlib import Path

from .cases import ROOT


def project_command(argv):
    parser = argparse.ArgumentParser(prog="python -m codepilot")
    commands = parser.add_subparsers(dest="command", required=True)
    query = commands.add_parser("search", help="本地 AST / BM25 检索")
    query.add_argument("folder", type=Path)
    query.add_argument("query")
    repair = commands.add_parser("repair", help="仅提交用于修复的项目代码给 DeepSeek")
    repair.add_argument("folder", type=Path)
    repair.add_argument("--issue", required=True)
    repair.add_argument("--variant", choices=["once", "agent", "team"], default="team")
    repair.add_argument("--send-to-deepseek", action="store_true", required=True)
    serve = commands.add_parser("mcp", help="只读 MCP stdio server")
    serve.add_argument("folder", type=Path)
    export = commands.add_parser("sample", help="导出一个有缺陷的可复现 Python 示例")
    export.add_argument("task")
    export.add_argument("destination", type=Path)
    bench = commands.add_parser("bench", help="模型批量评测，默认仅运行一题")
    bench.add_argument("--task", default="invoice")
    replay = commands.add_parser(
        "verify", help="不调用模型，使用 Git 和 Docker 重新验证已有补丁"
    )
    replay.add_argument("--task", default="invoice")
    replay.add_argument(
        "--variant", choices=["once", "agent", "team", "all"], default="team"
    )
    bench.add_argument(
        "--variant", choices=["once", "agent", "team", "all"], default="team"
    )
    args = parser.parse_args(argv)
    try:
        if args.command == "mcp":
            from .mcp_server import server

            server(args.folder).run(transport="stdio")
            return 0
        if (
            args.command in ("repair", "bench")
            and not os.getenv("DEEPSEEK_API_KEY", "").strip()
        ):
            parser.error("缺少 DEEPSEEK_API_KEY")
        if args.command in ("search", "repair"):
            from .repository import Index, read_repo

            files = read_repo(args.folder)
            if args.command == "search":
                print(
                    json.dumps(
                        Index(files).find(args.query), ensure_ascii=False, indent=2
                    )
                )
                return 0
            from .pipeline import run_project

            result = run_project(
                files,
                args.issue,
                args.variant,
                emit=lambda row: print(
                    row["kind"],
                    row["seconds"],
                    row["data"].get("message", ""),
                    flush=True,
                ),
            )
            print(result)
            return int(result["status"] != "passed")
        from .benchmark import TASKS, execute_suite

        if args.task not in TASKS and not (
            args.command in ("bench", "verify") and args.task == "all"
        ):
            parser.error("样例名可选 " + ", ".join(TASKS))
        if args.command == "sample":
            args.destination.mkdir(parents=True, exist_ok=False)
            for name, src in TASKS[args.task].project().items():
                path = args.destination / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(src, encoding="utf8", newline="\n")
            print(TASKS[args.task].issue)
            return 0
        variants = (
            ["once", "agent", "team"] if args.variant == "all" else [args.variant]
        )
        keys = list(TASKS) if args.task == "all" else [args.task]
        if args.command == "verify":
            from .verify import verify

            ok = True
            for key in keys:
                for variant in variants:
                    passed = verify(key, variant)
                    print(key, variant, "PASS" if passed else "FAIL", flush=True)
                    ok = ok and passed
            return int(not ok)
        directory = ROOT / "runs" / datetime.now().strftime("bench-%Y%m%d-%H%M%S")
        results = execute_suite(keys, variants, directory)
        print(directory / "scores.json")
        return int(any(r["status"] != "passed" for r in results))
    except (ValueError, RuntimeError, OSError, ImportError) as e:
        parser.error(str(e))
