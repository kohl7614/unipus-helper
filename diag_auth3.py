#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""诊断3:逆向学校选择页 → 搜索接口 → 拿 school_id → 加载学生绑定页拿提交接口。"""
from __future__ import annotations

import json
import re
from pathlib import Path

from uc_common import RECON_DUMP
from uc_browser import open_browser

BASE_A = "https://u.unipus.cn"
SCHOOL_NAME = "广东财经大学"


def grab_js(page, html, tag):
    js_dir = RECON_DUMP / "auth_js"
    js_dir.mkdir(parents=True, exist_ok=True)
    import requests
    sess = requests.Session()
    sess.headers["User-Agent"] = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130.0.0.0 Safari/537.36"
    out = []
    for s in re.findall(r'<script[^>]+src="([^"]+)"', html):
        u2 = s if s.startswith("http") else f"{BASE_A}{'' if s.startswith('/') else '/'}{s}"
        name = re.sub(r"[^A-Za-z0-9._-]", "_", u2.split("/")[-1].split("?")[0])[:70]
        try:
            r = sess.get(u2, timeout=20)
            (js_dir / f"{tag}_{name}").write_bytes(r.content)
            out.append(f"{tag}_{name}")
        except Exception as e:
            print(f"  [js!] {u2[:80]}: {e}")
    return out


def main():
    pw, ctx, page = open_browser(headless=True)
    # 1. 学校选择页
    page.goto(f"{BASE_A}/toSelectSchool", wait_until="networkidle", timeout=60000)
    page.wait_for_timeout(3000)
    html = page.content()
    (RECON_DUMP / "selectSchool.html").write_text(html, encoding="utf-8")
    files = grab_js(page, html, "selSch")
    print(f"[diag3] toSelectSchool HTML {len(html)}B, JS: {files}")
    inline = "\n".join(re.findall(r"<script(?![^>]*src)[^>]*>(.*?)</script>", html, re.S))
    (RECON_DUMP / "selectSchool_inline.js").write_text(inline, encoding="utf-8")
    print("[diag3] inline 关键行:")
    for m in re.finditer(r"[^\n]*(ajax|url|search|query|school|list)[^\n]*", inline, re.I):
        line = m.group(0).strip()[:170]
        if line and not line.startswith("//"):
            print("   ", line)
    # 2. 页面上的搜索输入框 → 模拟搜索"广东财经大学",抓接口请求
    items = []
    page.on("request", lambda r: items.append(
        {"url": r.url, "method": r.method, "post": (r.post_data or "")[:300]}
    ) if "school" in r.url.lower() or "api" in r.url.lower() else None)
    try:
        inp = page.query_selector("input[type='text'], input:not([type])")
        if inp:
            inp.fill(SCHOOL_NAME)
            page.keyboard.press("Enter")
            page.wait_for_timeout(3000)
    except Exception as e:
        print(f"  [search] 模拟搜索失败: {e}")
    page.wait_for_timeout(2000)
    html2 = page.content()
    (RECON_DUMP / "selectSchool_searched.html").write_text(html2, encoding="utf-8")
    # 从结果页找学校 id
    m = re.search(SCHOOL_NAME + r"[^<]*", html2)
    print(f"[diag3] 搜索结果片段: {m.group(0)[:120] if m else '(未找到文本)'}")
    ids = re.findall(r"school[_-]?id['\"]?\s*[:=]\s*['\"]?(\d+)", html2, re.I)
    print(f"[diag3] 结果页里的 school_id 候选: {ids[:10]}")
    print("[diag3] 捕获的请求:")
    for it in items[:20]:
        print(f"   {it['method']} {it['url'][:100]}  {it['post'][:120]}")
    ctx.close()
    pw.stop()


if __name__ == "__main__":
    main()
