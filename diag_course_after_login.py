#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""登录后:刷新课程详情页,抓全部接口+页面结构(学习入口/课程ID)。"""
import json
import re

from uc_browser import open_browser, release_browser, ResponseCapture
from uc_common import RECON_DUMP

COURSE_URL = "https://uai.unipus.cn/app/cmgt/resource-detail/20001314089"


def main():
    pw, ctx, page = open_browser()
    cap = ResponseCapture(keywords=None)
    cap.attach(page)
    print(f"[goto] {COURSE_URL}")
    try:
        page.goto(COURSE_URL, wait_until="domcontentloaded", timeout=60000)
    except Exception as e:
        print(f"[goto!] {e}")
    page.wait_for_timeout(12000)
    print(f"[URL] {page.url[:110]}")
    try:
        txt = page.inner_text("body")
        print(f"[文本(前 500)] {re.sub(chr(10) + '+', ' | ', txt[:500])}")
    except Exception as e:
        print(f"[文本读取失败] {e}")
    # 找链接/按钮(学习入口)
    try:
        els = page.evaluate(
            """() => Array.from(document.querySelectorAll('a,button,[class*=btn],[class*=study],[class*=learn]'))
                .map(e => ({tag: e.tagName, txt: (e.innerText||'').slice(0,25).replace(/\\n/g,' '),
                            href: (e.href||'').slice(0,90), cls: (e.className||'').toString().slice(0,40)}))
                .filter(e => e.txt)""")
        print("[链接/按钮]")
        for e in els[:25]:
            print("  ", json.dumps(e, ensure_ascii=False))
    except Exception as e:
        print(f"[元素读取失败] {e}")
    n = cap.save(RECON_DUMP / "uai_capture2.json")
    print(f"[抓包] {n} 条 → recon_dump/uai_capture2.json")
    for it in cap.items:
        u = it["url"]
        if re.search(r"\.(js|css|png|jpg|gif|ico|woff|svg|ttf)(\?|$)", u) or "hm." in u:
            continue
        b = (it.get("body") or "")
        rsp = ""
        if b and b != "<js>" and not b.startswith("<!"):
            rsp = " => " + re.sub(r"\s+", " ", b)[:200]
        print(f"  {it['method']:4s} {it['status']} {u[:110]}{rsp}")
    release_browser(pw)


if __name__ == "__main__":
    main()
