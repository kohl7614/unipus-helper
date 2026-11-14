#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""U校园自动化助手 · CLI 入口

命令:
  uc login            首次人工登录并固化 Cookie(轮询等待,最长 40 分钟)
  uc recon            挂机抓包+逆向前端 JS → docs/recon.md
  uc study --unit N   课件学习进度自动化(心跳模拟+断点续跑)
  uc quiz  --unit N   单元测验自动做题(默认 dry-run,--commit 才提交)
  uc status           查看课程树进度概览
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from uc_common import (DOCS, LOGIN_WAIT_MAX_S, acquire_lock, ensure_dirs,
                       load_config, now_iso, progress_note, release_lock)
from uc_browser import (logged_in_evidence, open_browser, persist_session_cookies,
                        release_browser, repair_cookie_attributes,
                        restore_cookies, server_session_alive, wait_for_login,
                        backup_cookies, wait_url_stable)


# ---------------------------------------------------------------- login

def cmd_login(args):
    cfg = load_config()
    if not acquire_lock():
        print("[login!] 已有会话进程持锁(docs/.session.lock),先停掉再登录。")
        return 1
    try:
        print(f"[login] 打开 U校园: {cfg['home_url']}")
        pw, ctx, page = open_browser()
        page.goto(cfg["home_url"], wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(4000)

        if server_session_alive(page):
            print("[login] 会话有效(服务端认),直接复用。")
        else:
            ok = wait_for_login(page, LOGIN_WAIT_MAX_S)
            if not ok:
                progress_note("login: 等待人工登录超时(40 分钟),浏览器保持打开。")
                print("[login!] 超时退出。重新运行 uc login 再试。")
                release_browser(pw)
                return 2

        # 固化:先等 SSO 跳转链走完(URL 稳定,全套 cookie 种齐)再固化
        final = wait_url_stable(page)
        print(f"[login] 跳转稳定: {final[:80]}")
        backup = backup_cookies(ctx, tag="_before_persist")
        n = persist_session_cookies(page)
        repair_cookie_attributes(page)

        # 验证(CDP 常驻模式):刷新到首页,server_session_alive 严格判定(含游客态文本)
        home = cfg["home_url"]
        print("[login] 刷新首页验证会话……")
        page.goto(home, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(8000)   # 给 SSO 静默续签/跳转留时间
        wait_url_stable(page, settle_s=6)
        if server_session_alive(page):
            ev = logged_in_evidence(page)
            print(f"[ok] 会话验证通过(凭据: {ev};页面为登录态)。浏览器保持打开。")
            progress_note(f"login: 人工登录完成,严格验证通过(凭据 {ev})。浏览器常驻。")
            release_browser(pw)
            return 0
        # 验证失败 → 回滚备份,浏览器保持打开供检查
        print(f"[login!] 会话验证失败(url={page.url[:80]}) → 回滚备份。")
        restore_cookies(ctx, backup)
        progress_note("login: 固化后严格验证失败,已回滚备份;浏览器保持打开,可重试登录。")
        release_browser(pw)
        return 3
    finally:
        release_lock()


# ---------------------------------------------------------------- 占位(recon/study/quiz 后续阶段实现)

def cmd_recon(args):
    from uc_recon import cmd_recon as impl
    return impl(args)


def cmd_study(args):
    from uc_study import cmd_study as impl
    return impl(args)


def cmd_quiz(args):
    from uc_quiz import cmd_quiz as impl
    return impl(args)


def cmd_status(args):
    from uc_study import cmd_status as impl
    return impl(args)


# ---------------------------------------------------------------- main

def main(argv=None):
    ensure_dirs()
    ap = argparse.ArgumentParser(description="U校园自动化助手")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("login", help="首次人工登录并固化 Cookie(轮询等待)")

    p_recon = sub.add_parser("recon", help="挂机抓包+逆向 → docs/recon.md")
    p_recon.add_argument("--minutes", type=int, default=0,
                         help="挂机抓包时长(分钟,0=直到 Ctrl+C/文件信号)")

    p_study = sub.add_parser("study", help="课件学习进度自动化")
    p_study.add_argument("--unit", type=int, default=0, help="单元序号(1 起,0=全部)")
    p_study.add_argument("--max-nodes", type=int, default=0, help="本次最多处理节点数")
    p_study.add_argument("--loop", action="store_true", help="跑完一批自动续跑")

    p_quiz = sub.add_parser("quiz", help="单元测验自动做题(默认 dry-run)")
    p_quiz.add_argument("--unit", type=int, default=0, help="单元序号(1 起)")
    p_quiz.add_argument("--dry-run", action="store_true", default=True)
    p_quiz.add_argument("--commit", action="store_true", help="真实提交(默认 dry-run)")

    sub.add_parser("status", help="查看课程树进度概览")

    args = ap.parse_args(argv)
    return {"login": cmd_login, "recon": cmd_recon, "study": cmd_study,
            "quiz": cmd_quiz, "status": cmd_status}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main() or 0)
