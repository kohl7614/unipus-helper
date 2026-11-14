#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""打开用户提供的课程 URL(uai.unipus.cn),抓页面渲染+全部接口。"""
import json
import re

from uc_browser import open_browser, release_browser, ResponseCapture
from uc_common import RECON_DUMP

COURSE_URL = "https://uai.unipus.cn/app/cmgt/resource-detail/20001314089"


def main():
    pw, ctx, page = open_browser()
    cap = ResponseCapture(keywords=None)
    cap.attach(page)
    print(f"[open] {COURSE_URL}")
    try:
        page.goto(COURSE_URL, wait_until="domcontentloaded", timeout=60000)
    except Exception as e:
        print(f"[open!] goto 异常(继续): {e}")
    page.wait_for_timeout(10000)
    url = page.url
    txt = ""
    try:
        txt = page.inner_text("body")
    except Exception:
        pass
    print(f"[最终 URL] {url[:110]}")
    print(f"[页面文本(前 400)] {re.sub(chr(10) + '+', ' | ', txt[:400])}")
    page.screenshot(path=str(RECON_DUMP / "uai_course.png"))
    n = cap.save(RECON_DUMP / "uai_capture.json")
    print(f"[抓包] {n} 条 → recon_dump/uai_capture.json")
    for it in cap.items:
        u = it["url"]
        if re.search(r"\.(js|css|png|jpg|gif|ico|woff|svg|ttf)(\?|$)", u) or "hm." in u:
            continue
        b = (it.get("body") or "")
        rsp = ""
        if b and b != "<js>" and not b.startswith("<!"):
            rsp = " => " + re.sub(r"\s+", " ", b)[:180]
        print(f"  {it['method']:4s} {it['status']} {u[:105]}{rsp}")
    release_browser(pw)


if __name__ == "__main__":
    main()
