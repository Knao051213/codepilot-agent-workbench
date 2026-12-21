import argparse
import os
import sys

from .agent import run
from .cases import CASES
from .model import dumps


def main():
    if len(sys.argv) > 1 and sys.argv[1] in {
        "search",
        "repair",
        "bench",
        "sample",
        "mcp",
        "verify",
    }:
        from .commands import project_command

        return project_command(sys.argv[1:])
    parser = argparse.ArgumentParser(
        description="CodePilot · Python 缺陷修复实验室",
        epilog="仓库命令: search, repair, bench, verify, sample, mcp。用各自的 --help 查看选项。",
    )
    parser.add_argument(
        "case", nargs="?", choices=[*CASES, "all", "web"], default="pages"
    )
    parser.add_argument("--mode", choices=["offline", "flash"], default="offline")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.case == "web":
        import uvicorn

        uvicorn.run("codepilot.web:app", host="127.0.0.1", port=args.port)
        return 0
    if args.mode == "flash" and not os.getenv("DEEPSEEK_API_KEY"):
        parser.error("请先设置 DEEPSEEK_API_KEY")
    passed = 0
    keys = list(CASES) if args.case == "all" else [args.case]
    for key in keys:
        for event in run(key, args.mode):
            kind, data = event["kind"], event["data"]
            if kind == "start":
                print(f"\n{CASES[key].title} | {data['model']} | runs/{data['id']}")
            elif kind == "tool":
                print("  →", data["name"], dumps(data["args"]), flush=True)
                if "diff" in data["result"]:
                    print(data["result"]["diff"])
            elif kind in ("baseline", "grade"):
                print(
                    "  " + ("复现" if kind == "baseline" else "验收"),
                    f"{data['passed']}/{data['total']}",
                )
            elif kind == "error":
                print(data["message"])
            elif kind == "finish":
                print(
                    f"  {data['status']} · {event['seconds']} s · {event['tokens']} tokens"
                )
                passed += data["status"] == "passed"
    print(f"\n通过 {passed}/{len(keys)} 道任务")
    return int(passed != len(keys))


if __name__ == "__main__":
    sys.exit(main())
