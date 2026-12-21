"""Windows 双击启动。只在前台进程使用密钥，关闭窗口即结束。"""

import getpass
import os
import socket
import threading
import webbrowser

import uvicorn


def main():
    if not os.getenv("DEEPSEEK_API_KEY", "").strip():
        key = getpass.getpass(
            "DeepSeek API Key（隐藏输入，直接按回车进入离线模式）> "
        ).strip()
        if key:
            os.environ["DEEPSEEK_API_KEY"] = key
            del key
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        url = f"http://127.0.0.1:{port}"
        print(f"打开 {url}  |  Ctrl+C 停止服务")
        threading.Timer(1.2, webbrowser.open, args=(url,)).start()
        config = uvicorn.Config("codepilot.web:app", host="127.0.0.1", port=port)
        uvicorn.Server(config).run(sockets=[sock])


if __name__ == "__main__":
    main()
