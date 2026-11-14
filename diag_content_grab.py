#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""导航节点 → 立即抓新签名 studentContent → 搜题目/答案字段。"""
import json
import re
import time

from uc_browser import open_browser, release_browser


def hunt(obj, path="", found=None):
    if found is None:
        found = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if re.search(r"question|answer|choice|option|correct|stem|isRight|score", k, re.I):
                found.append((path + "/" + k, str(v)[:150]))
            hunt(v, path + "/" + k, found)
    elif isinstance(obj, list):
        for i, v in enumerate(obj[:40]):
            hunt(v, f"{path}[{i}]", found)
    return found


def main():
    pw, ctx, page = open_browser()
    player = next((p for p in ctx.pages if "_ipublishpc_default" in p.url), None)
    ipub = next((f for f in player.frames if "ipub.unipus.cn" in f.url), None)
    # 1. 重新导航 u1g16(触发新签名资源加载)
    player.evaluate("(h) => { location.hash = h; }",
                    "#/course-v3:8d1e3b52700416e+cjyyzhstsjc+20260622/courseware/u1/u1g13/u1g53")
    time.sleep(8)
    # 可能 iframe 重建了
    ipub = next((f for f in player.frames if "ipub.unipus.cn" in f.url), None)
    player.evaluate(
        "() => document.querySelectorAll('.ant-modal-wrap,.ant-modal,.ant-modal-mask,[class*=modal]').forEach(e=>e.style.display='none')")
    time.sleep(2)
    # 2. 抓新 performance entries
    r = ipub.evaluate(
        """() => performance.getEntriesByType('resource')
            .map(e => e.name).filter(u => u.includes('studentContent')).slice(-3)""")
    print("[新签名 URL]", [u[:110] for u in r])
    if not r:
        print("[!] 没抓到 studentContent 请求")
        release_browser(pw)
        return 1
    # 3. 立即 fetch 最新 URL
    full = ipub.evaluate("async (u) => (await (await fetch(u, {credentials:'include'})).text())", r[-1])
    print(f"[studentContent] {len(full)}B")
    data = json.loads(full)
    with open("docs/studentContent_latest.json", "w", encoding="utf-8") as f:
        json.dump(data, ensure_ascii=False, indent=1)
    found = hunt(data)
    print(f"[题目相关键] {len(found)} 处(前 30):")
    for p, v in found[:30]:
        print(f"  {p} = {v[:120]}")
    release_browser(pw)


if __name__ == "__main__":
    main()
