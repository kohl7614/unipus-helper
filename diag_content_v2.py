#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""response 监听抓 studentContent(响应体直取),Python 侧下载签名 URL。"""
import json
import re
import time

import requests

from uc_browser import open_browser, release_browser


def hunt(obj, path="", found=None):
    if found is None:
        found = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if re.search(r"question|answer|choice|option|correct|stem|isRight|score|judge", k, re.I):
                found.append((path + "/" + k, str(v)[:150]))
            hunt(v, path + "/" + k, found)
    elif isinstance(obj, list):
        for i, v in enumerate(obj[:40]):
            hunt(v, f"{path}[{i}]", found)
    return found


def main():
    pw, ctx, page = open_browser()
    player = next((p for p in ctx.pages if "_ipublishpc_default" in p.url), None)
    grabbed = {}   # url -> body

    def on_resp(resp):
        try:
            u = resp.url
            if "studentContent" in u and u not in grabbed:
                grabbed[u] = resp.text()
                print(f"[grab] {len(grabbed[u])}B  {u[:100]}")
        except Exception:
            pass

    player.on("response", on_resp)
    # 导航到 u1g16(While you listen Task 1,有判断题)
    player.evaluate("(h) => { location.hash = h; }",
                    "#/course-v3:8d1e3b52700416e+cjyyzhstsjc+20260622/courseware/u1/u1g15/u1g16")
    for _ in range(20):
        time.sleep(1)
        if grabbed:
            break
    if not grabbed:
        print("[!] 导航后未抓到 studentContent")
        release_browser(pw)
        return 1
    url, body = next(iter(grabbed.items()))
    if len(body) < 50:   # 响应体读取失败 → Python 下载签名 URL
        print("[响应体空] 用 requests 下载签名 URL……")
        r = requests.get(url, timeout=30)
        body = r.text
        print(f"[requests] {len(body)}B status={r.status_code}")
    data = json.loads(body)
    with open("docs/studentContent_u1g16.json", "w", encoding="utf-8") as f:
        json.dump(data, ensure_ascii=False, indent=1)
    print(f"→ docs/studentContent_u1g16.json ({len(body)}B)")
    found = hunt(data)
    print(f"[题目相关键] {len(found)} 处(前 35):")
    for p, v in found[:35]:
        print(f"  {p} = {v[:120]}")
    release_browser(pw)


if __name__ == "__main__":
    main()
