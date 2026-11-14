#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 cookies_backup_before_persist.json 恢复完整 SSO 会话并固化。

背景(login 第 3 次教训):检测到凭据就固化,时机太早(SSO 跳转链未走完,TGC 等未种上),
固化了半套 → 服务端不认。但固化前的备份是完整会话 → 恢复→等稳定→重新固化。
"""
from __future__ import annotations

import re
import sys
import time

from uc_common import DOCS, load_config, progress_note
from uc_browser import (backup_cookies, logged_in_evidence, open_browser,
                        persist_session_cookies, repair_cookie_attributes,
                        restore_cookies)

BACKUP = DOCS / "cookies_backup_before_persist.json"


def wait_url_stable(page, settle_s: int = 12, poll: float = 1.0) -> str:
    """等 URL 跳转稳定(SSO 会连跳几次),返回最终 URL。"""
    last, stable_for = "", 0.0
    deadline = time.time() + settle_s * 3
    while time.time() < deadline:
        url = page.url or ""
        if url == last:
            stable_for += poll
            if stable_for >= settle_s:
                return url
        else:
            last, stable_for = url, 0.0
        time.sleep(poll)
    return last


def main() -> int:
    cfg = load_config()
    if not BACKUP.exists():
        print(f"[restore!] 备份不存在: {BACKUP}")
        return 1
    pw, ctx, page = open_browser()
    print("[restore] 写入备份 cookie(完整会话集,含 TGC)……")
    if not restore_cookies(ctx, BACKUP):
        return 1
    print("[restore] 打开首页,等待 SSO 静默续签/跳转稳定……")
    page.goto(cfg["home_url"], wait_until="domcontentloaded", timeout=60000)
    final_url = wait_url_stable(page)
    ev = logged_in_evidence(page)
    kicked = bool(re.search(r"sso\.unipus\.cn/sso/login|passport|/login\b", final_url.lower()))
    print(f"[restore] 最终 URL: {final_url[:90]}")
    print(f"[restore] 凭据证据: {ev or '(无)'}")
    if kicked or not ev:
        print("[restore!] 备份会话已失效(服务端不认),需要重新 uc login。")
        page.wait_for_timeout(15000)
        ctx.close(); pw.stop()
        return 2
    # 会话活着 → 等 SSO 流程把全套 cookie 种齐(已在稳定 URL 上) → 重新固化
    time.sleep(5)
    print("[restore] 会话有效!重新固化(此刻快照为完整集)……")
    persist_session_cookies(page)
    repair_cookie_attributes(page)
    # 端到端终验:关闭重开
    ctx.close(); pw.stop()
    print("[restore] 重开浏览器终验……")
    pw2, ctx2, page2 = open_browser()
    page2.goto(cfg["home_url"], wait_until="domcontentloaded", timeout=60000)
    final2 = wait_url_stable(page2)
    ev2 = logged_in_evidence(page2)
    kicked2 = bool(re.search(r"sso\.unipus\.cn/sso/login|passport|/login\b", final2.lower()))
    if ev2 and not kicked2:
        backup_cookies(ctx2, tag="_verified")   # 留一份验证过的快照
        print(f"[ok] 恢复+固化终验通过(凭据 {ev2},URL 未被踢到登录页)。")
        progress_note("restore: 从 backup_before_persist.json 恢复完整 SSO 会话成功并固化,终验通过。")
        ctx2.close(); pw2.stop()
        return 0
    print(f"[restore!] 终验失败(ev={ev2!r}, url={final2[:80]})。")
    progress_note(f"restore: 终验失败(ev={ev2!r}, url={final2[:80]})。")
    ctx2.close(); pw2.stop()
    return 3


if __name__ == "__main__":
    sys.exit(main())
