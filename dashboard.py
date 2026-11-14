#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""U校园自动化助手 · 可视化仪表盘(模式照抄参考项目 dashboard.py,Windows 适配)。

  python dashboard.py  →  http://127.0.0.1:8765

- stdlib http.server,无第三方依赖;前端轮询状态接口,后端读日志文件尾部(非流式)
- 进程检测:参考项目用 pgrep(macOS),Windows 换 tasklist /FI 匹配命令行
"""
from __future__ import annotations

import json
import subprocess
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from uc_common import BASE, DOCS, LOGS, STATE_PATH

PORT = 8765
HTML_PATH = BASE / "dashboard.html"
RUN_LOG = LOGS / "dashboard_run.log"

LOCK = threading.Lock()
RUN_STATE = {"running": False, "pid": None, "cmd": ""}


def _proc_running(needle: str) -> bool:
    """Windows 版 pgrep -f:tasklist 输出不含命令行,改用 wmic 兼容查询。"""
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             f"(Get-CimInstance Win32_Process | Where-Object {{$_.CommandLine -like '*{needle}*'}}).ProcessId"],
            capture_output=True, text=True, timeout=15).stdout.strip()
        return bool(out)
    except Exception:
        return False


def _kill_proc(pid: int):
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)


def _tail(path: Path, n: int = 4000) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[-n:]
    except OSError:
        return ""


def start_subprocess(script: str, args: list[str]):
    """从仪表盘启动刷课子进程,日志落 docs/logs/,waiter 线程负责复位状态。"""
    global RUN_STATE
    with LOCK:
        if RUN_STATE["running"]:
            return {"ok": False, "msg": "已有任务在跑"}
        RUN_LOG.write_text("", encoding="utf-8")
        proc = subprocess.Popen(
            ["python", "-u", str(BASE / script)] + args,
            stdout=open(RUN_LOG, "ab"), stderr=subprocess.STDOUT, cwd=str(BASE))
        RUN_STATE = {"running": True, "pid": proc.pid, "cmd": f"{script} {' '.join(args)}"}

        def waiter():
            proc.wait()
            RUN_STATE["running"] = False
        threading.Thread(target=waiter, daemon=True).start()
        return {"ok": True, "pid": proc.pid}


def hw_summary():
    """从 state.json 汇总进度(recon 后补充字段语义)。"""
    try:
        st = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}
    total = done = 0
    chapters = []
    for ui, u in enumerate(st.get("units") or [], start=1):
        ns = u.get("nodes", [])
        d = sum(1 for n in ns if n.get("complete"))
        total += len(ns); done += d
        chapters.append({"unit": ui, "title": u.get("title", ""), "total": len(ns), "done": d})
    return {"chapters": chapters, "total": total, "done": done,
            "updated_at": st.get("updated_at", ""), "manual_nodes": st.get("manual_nodes", [])}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # 静默
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            try:
                body = HTML_PATH.read_bytes()
            except OSError:
                body = "<h1>dashboard.html 缺失</h1>".encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/api/progress":
            self._json({"hw": hw_summary(), "run": RUN_STATE, "log": _tail(RUN_LOG)})
        elif self.path == "/api/answers":
            try:
                self._json(json.loads((DOCS / "answers.json").read_text(encoding="utf-8")))
            except Exception:
                self._json({})
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        try:
            payload = json.loads(self.rfile.read(n) or b"{}")
        except json.JSONDecodeError:
            payload = {}
        if self.path == "/api/run/study":
            unit = int(payload.get("unit") or 0)
            args = ["--unit", str(unit)] if unit else []
            self._json(start_subprocess("uc.py", ["study"] + args))
        elif self.path == "/api/run/quiz":
            unit = int(payload.get("unit") or 0)
            if not unit:
                self._json({"ok": False, "msg": "需要 unit 参数"})
            else:
                self._json(start_subprocess("uc.py", ["quiz", "--unit", str(unit), "--dry-run"]))
        elif self.path == "/api/run/stop":
            pid = RUN_STATE.get("pid")
            if pid:
                _kill_proc(pid)
                RUN_STATE["running"] = False
            self._json({"ok": True})
        else:
            self._json({"error": "not found"}, 404)


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"dashboard → http://127.0.0.1:{PORT}")
    threading.Timer(1.0, lambda: webbrowser.open(f"http://127.0.0.1:{PORT}")).start()
    srv.serve_forever()


if __name__ == "__main__":
    main()
