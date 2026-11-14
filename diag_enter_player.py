#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""点「开始学习」进播放器页,抓学习页接口+心跳真实格式。"""
import json
import re
import time

from uc_browser import open_browser, release_browser, ResponseCapture
from uc_common import RECON_DUMP


def interesting(u: str) -> bool:
    if re.search(r"\.(js|css|png|jpg|gif|ico|woff|svg|ttf|webp|mp4|m3u8|ts)(\?|$)", u):
        return False
    if "hm." in u or "chrome-extension" in u:
        return False
    return True


def dump_caps(cap, tag):
    for it in cap.items:
        u = it["url"]
        if not interesting(u):
            continue
        b = (it.get("body") or "")
        rsp = ""
        if b and b != "<js>" and not b.startswith("<!"):
            rsp = " => " + re.sub(r"\s+", " ", b)[:220]
        print(f"  [{tag}] {it['method']:4s} {it['status']} {u[:118]}{rsp}")


def main():
    pw, ctx, page = open_browser()
    cap = ResponseCapture(keywords=None)
    cap.attach(page)
    # 找「开始学习」按钮点击
    btn = None
    for sel in ("button:has-text('开始学习')", ".courses-info_but:has-text('开始学习')"):
        try:
            btn = page.query_selector(sel)
            if btn:
                break
        except Exception:
            continue
    if not btn:
        print("[!] 找不到「开始学习」按钮")
        return 1
    pages_before = {p.url for p in ctx.pages}
    print("[click] 开始学习……")
    try:
        with ctx.expect_page(timeout=15000) as popup_info:
            btn.click()
        new_page = popup_info.value
        cap.attach(new_page)
        print(f"[新标签] {new_page.url[:120]}")
        page = new_page
    except Exception:
        print("[无新标签] 检查当前页跳转")
        time.sleep(8)
        new_urls = {p.url for p in ctx.pages} - pages_before
        print("新增页面:", [u[:100] for u in new_urls])
        for p in ctx.pages:
            if p.url not in pages_before:
                page = p
                cap.attach(page)
                break
    page.wait_for_timeout(15000)
    print(f"[播放器 URL] {page.url[:130]}")
    try:
        txt = page.inner_text("body")
        print(f"[播放器文本(前 300)] {re.sub(chr(10) + '+', ' | ', txt[:300])}")
    except Exception as e:
        print(f"[文本] {e}")
    time.sleep(10)   # 再等心跳类请求
    cap.save(RECON_DUMP / "player_capture.json")
    print(f"[抓包] → recon_dump/player_capture.json({len(cap.items)} 条)")
    dump_caps(cap, "player")
    # 列出当前全部标签页
    print("[全部标签页]")
    for p in ctx.pages:
        print("  ", p.url[:120])
    release_browser(pw)


if __name__ == "__main__":
    main()
