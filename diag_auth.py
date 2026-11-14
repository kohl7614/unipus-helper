#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""诊断认证墙:headless 加载 newIndex 认证页,抓页面 JS/接口,逆向认证提交逻辑。

游客态即可(认证弹窗是前端渲染)。产出:
  recon_dump/auth_page.html       认证页 HTML
  recon_dump/auth_js/*.js         页面全部 JS
  recon_dump/auth_capture.json    页面全部请求
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from uc_common import RECON_DUMP, UA
from uc_browser import open_browser

AUTH_URL = "https://u.unipus.cn/newIndex?school_id="


def main():
    js_dir = RECON_DUMP / "auth_js"
    js_dir.mkdir(parents=True, exist_ok=True)
    items = []

    pw, ctx, page = open_browser(headless=True)
    page.on("response", lambda r: items.append({
        "url": r.url, "status": r.status,
        "ct": (r.headers or {}).get("content-type", "")}) if not r.url.startswith("data:") else None)
    page.goto(AUTH_URL, wait_until="networkidle", timeout=60000)
    page.wait_for_timeout(5000)
    html = page.content()
    (RECON_DUMP / "auth_page.html").write_text(html, encoding="utf-8")
    print(f"[diag] 页面标题: {page.title()}")
    print(f"[diag] HTML {len(html)}B → recon_dump/auth_page.html")

    # 从 HTML 提取 script src
    srcs = re.findall(r'<script[^>]+src="([^"]+)"', html)
    print(f"[diag] 页面引用 {len(srcs)} 个 JS:")
    import requests
    sess = requests.Session()
    sess.headers["User-Agent"] = UA
    for s in srcs:
        url = s if s.startswith("http") else f"https://u.unipus.cn{'' if s.startswith('/') else '/index.html/'}{s}"
        name = re.sub(r"[^A-Za-z0-9._-]", "_", url.split("/")[-1].split("?")[0])[:70]
        try:
            r = sess.get(url, timeout=20)
            (js_dir / name).write_bytes(r.content)
            print(f"  ✓ {name} ({len(r.content)}B)  {url[:90]}")
        except Exception as e:
            print(f"  ✗ {url[:90]}: {e}")
    # 内联 script 里的接口线索
    inline = "\n".join(re.findall(r"<script(?![^>]*src)[^>]*>(.*?)</script>", html, re.S))
    (RECON_DUMP / "auth_inline.js").write_text(inline, encoding="utf-8")
    for kw in ("认证", "school", "student", "verify", "check", "auth", "api"):
        for m in re.finditer(r"[^\n]*" + kw + r"[^\n]*", inline):
            line = m.group(0).strip()[:150]
            if line:
                print(f"  [inline:{kw}] {line}")
    (RECON_DUMP / "auth_capture.json").write_text(
        json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[diag] 共记录 {len(items)} 个请求 → recon_dump/auth_capture.json")
    ctx.close()
    pw.stop()


if __name__ == "__main__":
    main()
