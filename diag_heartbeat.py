#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""关弹窗 → 进 Unit 1 第一节 → 观察 90s 真实心跳。"""
import json
import re
import time

from uc_browser import open_browser, release_browser, ResponseCapture
from uc_common import RECON_DUMP

WATCH = ("readingtime", "heartbeat", "progress", "study", "record", "answer",
         "submit", "duration", "userActivities", "unipusio", "sync", "learn")


def main():
    pw, ctx, page = open_browser()
    player = None
    for p in ctx.pages:
        if "_ipublishpc_default" in p.url:
            player = p
    if player is None:
        print("[!] 无播放器页")
        release_browser(pw)
        return 1
    cap = ResponseCapture(keywords=None)
    cap.attach(player)
    # 1. 关掉规则弹窗
    for sel in ("button:has-text('我知道了')", ".ant-modal button:has-text('知道了')",
                "button:has-text('确定')"):
        try:
            b = player.query_selector(sel)
            if b and b.is_visible():
                b.click()
                print(f"[弹窗] 已点: {sel}")
                player.wait_for_timeout(1500)
                break
        except Exception:
            continue
    # 2. 点目录/第一节(找 Unit 1 的第一个可点节点)
    clicked = ""
    for sel in ("text=Learning objectives", "text=Opening up", "text=教程目录",
                "[class*=catalog] li >> nth=1", "[class*=tree] >> nth=1"):
        try:
            el = player.query_selector(sel)
            if el and el.is_visible():
                el.click()
                clicked = sel
                print(f"[导航] 已点: {sel}")
                player.wait_for_timeout(6000)
                break
        except Exception:
            continue
    print(f"[当前 URL] {player.url[:120]}")
    # 3. 观察 90s 心跳
    print("[观察 90s 心跳……]")
    t0 = time.time()
    seen = []
    while time.time() - t0 < 90:
        time.sleep(5)
        for it in cap.items[-12:]:
            u = it["url"]
            if any(k in u.lower() for k in WATCH) and (u, it["ts"]) not in [(x["u"], x["ts"]) for x in seen]:
                seen.append({"u": u, "ts": it["ts"], "m": it["method"], "status": it["status"],
                             "post": it.get("post_data", "")[:260], "body": (it.get("body") or "")[:200]})
                print(f"  {it['ts'][11:19]} {it['method']:4s} {it['status']} {u[:118]}")
                if it.get("post_data"):
                    print(f"       POST: {it['post_data'][:260]}")
                if (it.get("body") or "") and not (it.get("body") or "").startswith("<!"):
                    print(f"       RSP: {it['body'][:180]}")
    cap.save(RECON_DUMP / "heartbeat_capture.json")
    with open(RECON_DUMP / "heartbeat_seen.json", "w", encoding="utf-8") as f:
        json.dump(seen, f, ensure_ascii=False, indent=1)
    print(f"[完成] {len(seen)} 条关键请求 → recon_dump/heartbeat_seen.json")
    release_browser(pw)


if __name__ == "__main__":
    main()
