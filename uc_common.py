#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""U校园自动化助手 · 公共设施:配置 / 状态落盘 / 节奏 / 锁。

沿袭参考项目(优学院作业助手)的已验证模式,Windows 环境。
"""
from __future__ import annotations

import json
import random
import sys
import time
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
DOCS = BASE / "docs"
LOGS = DOCS / "logs"
RECON_DUMP = BASE / "recon_dump"

CONFIG_PATH = BASE / "config.json"
STATE_PATH = DOCS / "state.json"
ANSWERS_PATH = DOCS / "answers.json"
LOCK_PATH = DOCS / ".session.lock"

UNIPUS_HOME = "https://u.unipus.cn/"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36")

DEFAULT_CONFIG = {
    "home_url": UNIPUS_HOME,
    "course_id": "",            # recon 后从课程页 URL 提取
    "llm": {"providers": [{"name": "glm", "api_key": ""}]},
    "pace": {
        "page_min_wait": 5, "page_max_wait": 15,      # 文本页停留
        "article_min_wait": 25, "article_max_wait": 45,  # 长文停留
        "gap_min": 30, "gap_max": 50,                 # 跨节/跨题间隔(防风控)
        "think_min": 3, "think_max": 9,               # 答题前思考
        "submit_min": 30, "submit_max": 50,           # quiz 提交间隔
        "max_nodes_per_run": 999,
    },
}

LOGIN_WAIT_MAX_S = 40 * 60   # 人工登录最长等待(启动提示词要求)


def load_config() -> dict:
    merged = json.loads(json.dumps(DEFAULT_CONFIG))
    if CONFIG_PATH.exists():
        try:
            cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            merged.update({k: v for k, v in cfg.items() if k != "pace"})
            merged["pace"].update(cfg.get("pace") or {})
        except Exception as e:
            print(f"[config!] config.json 解析失败,用默认配置: {e}")
    else:
        save_config(merged)
    return merged


def save_config(cfg: dict) -> None:
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def pace(cfg: dict):
    return cfg["pace"]


def rnd(a: float, b: float) -> float:
    return random.uniform(a, b)


def sleep_log(sec: float, why: str = "") -> None:
    """分段睡眠+单行倒计时(参考项目 sleep_log 模式,不超后台 10 分钟上限靠调用方拆分)。"""
    left = float(sec)
    while left > 0:
        step = min(10.0, left)
        if why:
            print(f"    [wait {left:5.0f}s] {why}", end="\r", flush=True)
        time.sleep(step)
        left -= step
    if why:
        print(" " * 72, end="\r", flush=True)


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def ensure_dirs() -> None:
    for d in (DOCS, LOGS, RECON_DUMP, BASE / "tests"):
        d.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------- state.json

def load_state() -> dict:
    if STATE_PATH.exists():
        try:
            return json.loads(STATE_PATH.read_text(encoding="utf-8"))
        except Exception as e:
            print(f"[state!] state.json 损坏,备份后重建: {e}")
            STATE_PATH.rename(STATE_PATH.with_suffix(".corrupt.json"))
    return {"updated_at": "", "units": [], "last_run": None, "manual_nodes": []}


def save_state(st: dict) -> None:
    st["updated_at"] = now_iso()
    STATE_PATH.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")


def load_answers() -> dict:
    if ANSWERS_PATH.exists():
        try:
            return json.loads(ANSWERS_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_answers(ans: dict) -> None:
    ANSWERS_PATH.write_text(json.dumps(ans, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------------------------------------------------------------- 会话互斥锁

def acquire_lock() -> bool:
    """锁文件含持有进程 PID;超过 30 分钟视为陈旧锁,直接接管。"""
    ensure_dirs()
    if LOCK_PATH.exists():
        try:
            info = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
            age = time.time() - info.get("ts", 0)
            if age < 1800 and info.get("pid") not in ("", None):
                return False
            print(f"[i] 发现陈旧锁(age={age:.0f}s),接管。")
        except Exception:
            pass
    LOCK_PATH.write_text(json.dumps({"pid": str(time.time()), "ts": time.time()}), encoding="utf-8")
    return True


def release_lock() -> None:
    try:
        LOCK_PATH.unlink()
    except FileNotFoundError:
        pass


def progress_note(text: str) -> None:
    """往 progress.md 追加一行(所有关键决策实时落盘)。"""
    p = DOCS / "progress.md"
    with p.open("a", encoding="utf-8") as f:
        f.write(f"- [{now_iso()}] {text}\n")


def die(msg: str, code: int = 1):
    print(f"[error] {msg}")
    progress_note(f"[error] {msg}")
    sys.exit(code)
