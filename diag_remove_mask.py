#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""强制移除规则弹窗遮罩 → 观察 ipub iframe 的学习心跳 120s。"""
import json
import re
import time

from uc_browser import open_browser, release_browser, ResponseCapture
from uc_common import RECON_DUMP

WATCH = ("readingtime", "heartbeat", "progress", "study", "record", "answer",
         "submit", "duration", "userActivities", "unipusio", "sync", "learn", "ipub")


def main():
    pw, ctx, page = open_browser()
    player = next((p for p in ctx.pages if "_ipublishpc_default" in p.url), None)
    if player is None:
        print("[!] 无播放器页")
        release_browser(pw)
        return 1
    # 1. 移除弹窗/遮罩(全部 modal 层 display:none)
    n = player.evaluate(
        """() => {
            let c = 0;
            document.querySelectorAll('.ant-modal-wrap, .ant-modal, .ant-modal-mask, [class*=modal]').forEach(e => {
                e.style.display = 'none'; c++;
            });
            return c;
        }"""
    )
    print(f"[移除] {n} 个 modal 层已隐藏")
    # 2. 挂抓包(主页面覆盖 iframe 请求) + 监听 WS
    cap = ResponseCapture(keywords=None)
    cap.attach(player)
    ws_log = []
    player.on("websocket", lambda ws: (ws_log.append(ws.url), ws.on(
        "framereceived", lambda p: ws_log.append(f"<- {str(p)[:200]}")),
        ws.on("framesent", lambda p: ws_log.append(f"-> {str(p)[:200]}"))))
    # 3. 观察 120s
    print("[观察 120s……]")
    t0, seen, sig = time.time(), [], set()
    while time.time() - t0 < 120:
        time.sleep(5)
        for it in cap.items:
            key = (it["url"], it["ts"])
            if key in sig:
                continue
            sig.add(key)
            u = it["url"].lower()
            if any(k in u for k in WATCH):
                seen.append(it)
                print(f"  {it['ts'][11:19]} {it['method']:4s} {it['status']} {it['url'][:118]}")
                if it.get("post_data"):
                    print(f"       POST: {it['post_data'][:280]}")
                b = (it.get("body") or "")
                if b and not b.startswith("<!"):
                    print(f"       RSP: {b[:200]}")
    cap.save(RECON_DUMP / "heartbeat2.json")
    with open(RECON_DUMP / "ws_log2.json", "w", encoding="utf-8") as f:
        json.dump(ws_log, f, ensure_ascii=False, indent=1)
    print(f"[完成] 心跳相关 {len(seen)} 条;WS 事件 {len(ws_log)} → recon_dump/heartbeat2.json, ws_log2.json")
    release_browser(pw)


if __name__ == "__main__":
    main()
