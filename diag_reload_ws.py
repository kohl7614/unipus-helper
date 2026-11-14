#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""刷新播放器页(WS 全部重建可监听)→ 移除弹窗 → 模拟阅读滚动 → 观察 150s。"""
import json
import re
import time

from uc_browser import open_browser, release_browser, ResponseCapture
from uc_common import RECON_DUMP

WATCH = ("readingtime", "heartbeat", "progress", "study", "record", "answer",
         "submit", "duration", "userActivities", "unipusio", "sync", "learn", "ipub", "course/api")


def main():
    pw, ctx, page = open_browser()
    player = next((p for p in ctx.pages if "_ipublishpc_default" in p.url), None)
    if player is None:
        print("[!] 无播放器页")
        release_browser(pw)
        return 1
    cap = ResponseCapture(keywords=None)
    cap.attach(player)
    ws_log = []

    def on_ws(ws):
        ws_log.append({"event": "connect", "url": ws.url[:200]})
        print(f"[WS] {ws.url[:130]}")
        ws.on("framereceived", lambda p: (ws_log.append({"dir": "<-", "data": str(p)[:400]}),
                                          print(f"  <- {str(p)[:220]}")))
        ws.on("framesent", lambda p: (ws_log.append({"dir": "->", "data": str(p)[:400]}),
                                      print(f"  -> {str(p)[:220]}")))
    player.on("websocket", on_ws)

    # 刷新(全部 WS 重建)
    print("[reload]")
    try:
        player.reload(wait_until="domcontentloaded", timeout=60000)
    except Exception as e:
        print(f"[reload!] {e}")
    player.wait_for_timeout(10000)
    # 移除弹窗
    n = player.evaluate(
        "() => { let c=0; document.querySelectorAll('.ant-modal-wrap,.ant-modal,.ant-modal-mask,[class*=modal]').forEach(e=>{e.style.display='none';c++;}); return c; }")
    print(f"[移除 modal] {n} 层")
    # 找教材 iframe 并模拟阅读(滚动+点击)
    ipub = next((f for f in player.frames if "ipub.unipus.cn" in f.url), None)
    print(f"[教材 iframe] {ipub.url[:100] if ipub else '(无)'}")
    t0, sig = time.time(), set()
    scroll_round = 0
    while time.time() - t0 < 150:
        time.sleep(5)
        # 每 15s 模拟一次滚动(真实阅读行为)
        if ipub and int(time.time() - t0) % 15 == 0 and scroll_round < 9:
            try:
                ipub.evaluate("() => window.scrollBy(0, 300)")
                scroll_round += 1
                print(f"[模拟阅读] 滚动第 {scroll_round} 次")
            except Exception:
                pass
        for it in cap.items:
            key = (it["url"], it["ts"])
            if key in sig:
                continue
            sig.add(key)
            u = it["url"].lower()
            if any(k in u for k in WATCH):
                print(f"  {it['ts'][11:19]} {it['method']:4s} {it['status']} {it['url'][:118]}")
                if it.get("post_data"):
                    print(f"       POST: {it['post_data'][:300]}")
                b = (it.get("body") or "")
                if b and not b.startswith("<!"):
                    print(f"       RSP: {b[:200]}")
    cap.save(RECON_DUMP / "heartbeat3.json")
    with open(RECON_DUMP / "ws_log3.json", "w", encoding="utf-8") as f:
        json.dump(ws_log, f, ensure_ascii=False, indent=1)
    release_browser(pw)


if __name__ == "__main__":
    main()
