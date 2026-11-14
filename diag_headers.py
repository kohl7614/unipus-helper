#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""刷新播放器页,抓 course_progress 200 请求的完整请求头(鉴权方式逆向)。"""
import json

from uc_browser import open_browser, release_browser

CID = "course-v3:8d1e3b52700416e+cjyyzhstsjc+20260622"
OPEN_ID = "be8362d608d149c6a351e09109e6e14b"


def main():
    pw, ctx, page = open_browser()
    player = next((p for p in ctx.pages if "_ipublishpc_default" in p.url), None)
    if player is None:
        print("[!] 无播放器页")
        release_browser(pw)
        return 1
    captured = []

    def on_request(req):
        u = req.url
        if "course_progress" in u or "ipublish/token" in u:
            try:
                captured.append({
                    "url": u[:140],
                    "method": req.method,
                    "headers": {k: (v[:70] if k.lower() in ("authorization", "x-auth-token", "token", "x-annotator-auth-token", "cookie") else v)
                                for k, v in (req.all_headers() or {}).items()
                                if k.lower() not in ("accept-language", "sec-ch-ua", "sec-ch-ua-mobile",
                                                     "sec-ch-ua-platform", "sec-fetch-site", "sec-fetch-mode",
                                                     "sec-fetch-dest", "sec-fetch-user", "pragma", "cache-control",
                                                     "connection", "host")},
                    "post": (req.post_data or "")[:200],
                })
            except Exception as e:
                captured.append({"url": u[:80], "err": str(e)})

    player.on("request", on_request)
    try:
        player.reload(wait_until="domcontentloaded", timeout=60000)
    except Exception as e:
        print(f"[reload] {e}")
    player.wait_for_timeout(12000)
    print(f"captured {len(captured)} requests:")
    for c in captured[:6]:
        print(json.dumps(c, ensure_ascii=False, indent=1)[:1200])
        print("-" * 60)
    with open("recon_dump/auth_headers.json", "w", encoding="utf-8") as f:
        json.dump(captured, f, ensure_ascii=False, indent=1)
    print("→ recon_dump/auth_headers.json")
    release_browser(pw)


if __name__ == "__main__":
    main()
