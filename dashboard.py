#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""U校园自动化助手 · 可视化仪表盘(新体系版)。

  python dashboard.py  →  http://127.0.0.1:8765

数据源:
  docs/course_full.json   课程树(units→leaves)
  docs/state.json         done_keys(study 已刷) / quiz_last / oral_done
  ucontent course_progress(服务端真实 pass,页面内 fetch)
  docs/answers.json       答题缓存
API:
  GET  /api/overview      树+进度+题型统计+运行态
  POST /api/run/study|quiz|oral   一键执行(子进程,互斥锁)
  POST /api/run/stop
  GET  /api/run/status    运行态+日志尾部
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


def start_subprocess(args: list[str]):
    with LOCK:
        if RUN_STATE["running"]:
            return {"ok": False, "msg": "已有任务在跑(先停止)"}
        RUN_LOG.write_text("", encoding="utf-8")
        proc = subprocess.Popen(
            ["python", "-u"] + args,
            stdout=open(RUN_LOG, "ab"), stderr=subprocess.STDOUT, cwd=str(BASE))
        RUN_STATE.update({"running": True, "pid": proc.pid, "cmd": " ".join(args)})

        def waiter():
            proc.wait()
            RUN_STATE["running"] = False
        threading.Thread(target=waiter, daemon=True).start()
        return {"ok": True, "pid": proc.pid}


def _tail(path: Path, n: int = 6000) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[-n:]
    except OSError:
        return ""


def strip_html(s: str) -> str:
    import re
    return re.sub(r"<[^>]+>", "", s or "").replace("<", "").strip()


def load_course_tree():
    try:
        return json.loads((DOCS / "course_full.json").read_text(encoding="utf-8"))
    except Exception:
        return {"units": []}


def detect_running() -> dict:
    """识别外部 CLI 启动的任务进程(dashboard 重启后仍能看到)。"""
    import subprocess as sp
    try:
        out = sp.run(["powershell", "-NoProfile", "-Command",
                      "(Get-CimInstance Win32_Process | Where-Object {$_.CommandLine -like "
                      "'*uc_study.py*' -or $_.CommandLine -like '*uc_quiz.py*' -or $_.CommandLine -like '*uc_oral.py*'} "
                      "| Select-Object -First 1) | ForEach-Object {$_.CommandLine}"],
                     capture_output=True, text=True, timeout=15).stdout.strip()
        if out:
            cmd = " ".join(out.split()[-3:])[:80]
            return {"running": True, "pid": None, "cmd": f"(外部进程) {cmd}"}
    except Exception:
        pass
    return {"running": False, "pid": None, "cmd": ""}


def overview():
    cfg = {}
    try:
        cfg = json.loads((BASE / "config.json").read_text(encoding="utf-8"))
    except Exception:
        pass
    st = {}
    try:
        st = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except Exception:
        pass
    done_keys = set(st.get("done_keys") or [])
    tree = load_course_tree()
    units = []
    total_leaves = passed_total = 0
    for u in tree.get("units", []):
        unit_info = {"id": u.get("id"), "name": strip_html(u.get("name")), "leaves": 0,
                     "studyDone": 0, "serverPass": 0, "children": []}

        def walk(node, acc):
            nid = node.get("id")
            kids = node.get("children") or []
            name = strip_html(node.get("name"))[:45]
            item = {"id": nid, "name": name,
                    "studyDone": any(k.split("/")[-1] == nid or k.split("/")[-1].startswith(nid)
                                     for k in done_keys)}
            if not kids:
                acc["leaves"] += 1
                if item["studyDone"]:
                    acc["studyDone"] += 1
                item["leaf"] = True
            acc["children"].append(item)
            for k in kids:
                walk(k, acc)
        walk(u, unit_info)
        units.append(unit_info)
        total_leaves += unit_info["leaves"]
        passed_total += unit_info["studyDone"]
    answers = {}
    try:
        answers = json.loads((DOCS / "answers.json").read_text(encoding="utf-8"))
    except Exception:
        pass
    return {
        "course": cfg.get("course_id", ""),
        "student": {"name": cfg.get("student_name"), "num": cfg.get("student_num")},
        "units": units,
        "summary": {
            "totalLeaves": total_leaves,
            "studyDone": passed_total,
            "answersCached": len(answers),
            "quizLast": st.get("quiz_last"),
            "oralDone": st.get("oral_done", 0),
        },
        "updated_at": st.get("updated_at", ""),
        "external": detect_running(),
    }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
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
        elif self.path == "/api/overview":
            self._json({**overview(), "run": RUN_STATE, "log": _tail(RUN_LOG)})
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        try:
            payload = json.loads(self.rfile.read(n) or b"{}")
        except json.JSONDecodeError:
            payload = {}
        unit = str(payload.get("unit") or "")
        if self.path == "/api/run/study":
            args = ["uc_study.py"] + (["--unit", unit] if unit else []) + ["--loop"]
            self._json(start_subprocess(args))
        elif self.path == "/api/run/quiz":
            if not unit:
                self._json({"ok": False, "msg": "需要 unit"})
            else:
                args = ["uc_quiz.py", "--unit", unit]
                if payload.get("commit"):
                    args.append("--commit")
                self._json(start_subprocess(args))
        elif self.path == "/api/run/oral":
            args = ["uc_oral.py"] + (["--commit"] if payload.get("commit") else [])
            self._json(start_subprocess(args))
        elif self.path == "/api/run/stop":
            pid = RUN_STATE.get("pid")
            if pid:
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                               capture_output=True)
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
