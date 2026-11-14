#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""监听播放器页的 WebSocket 帧 + 持续请求 60s,抓真实心跳格式。"""
import json
import re
import time

from uc_browser import open_browser, release_browser
from uc_common import RECON_DUMP

WS_FRAMES = []


def on_ws(ws):
    url = ws.url
    print(f"[WS 连接] {url[:130]}")
    WS_FRAMES.append({"url": url, "frames": []})
    store = WS_FRAMES[-1]["frames"]

    def dump(direction, payload):
        if isinstance(payload, bytes):
            try:
                payload = payload.decode("utf-8", "replace")
            except Exception:
                payload = repr(payload)[:200]
        store.append({"dir": direction, "t": time.strftime("%H:%M:%S"), "data": str(payload)[:600]})
        if len(store) <= 40:
            print(f"  [{direction}] {str(payload)[:240]}")

    ws.on("framereceived", lambda p: dump("<-", p))
    ws.on("framesent", lambda p: dump("->", p))


def main():
    pw, ctx, page = open_browser()
    # 找播放器页(ipublishpc_default)
    player = None
    for p in ctx.pages:
        if "_ipublishpc_default" in p.url or "ucontent" in p.url:
            player = p
    if player is None:
        print("[!] 找不到播放器页,当前标签:")
        for p in ctx.pages:
            print("   ", p.url[:100])
        release_browser(pw)
        return 1
    print(f"[监听] {player.url[:110]}")
    player.on("websocket", on_ws)   # 新建/已有连接都会触发此事件(连接建立时回调)

    # 60s 观察
    t0 = time.time()
    requests_seen = []

    def on_req(req):
        u = req.url
        if re.search(r"\.(js|css|png|jpg|gif|woff|svg|webp)(\?|$)", u) or "hm." in u:
            return
        if any(k in u for k in ("readingtime", "heartbeat", "progress", "study", "record", "answer", "submit", "duration")):
            requests_seen.append({"m": req.method, "u": u[:130],
                                  "post": (req.post_data or "")[:300]})

    player.on("request", on_req)
    time.sleep(60)
    print(f"\n[60s 内关键请求] {len(requests_seen)} 条:")
    for r in requests_seen[:30]:
        print(f"  {r['m']:4s} {r['u'][:110]}")
        if r["post"]:
            print(f"       POST: {r['post'][:250]}")
    with open(RECON_DUMP / "ws_frames.json", "w", encoding="utf-8") as f:
        json.dump(WS_FRAMES, f, ensure_ascii=False, indent=1)
    print(f"\n[WS 帧] {sum(len(w['frames']) for w in WS_FRAMES)} 帧 → recon_dump/ws_frames.json")
    release_browser(pw)


if __name__ == "__main__":
    main()
