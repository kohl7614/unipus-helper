#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""诊断2:带会话加载 /toBingdingStu 学生绑定页,逆向认证表单与提交接口。"""
from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import unquote

from uc_common import RECON_DUMP
from uc_browser import open_browser

BASE_A = "https://u.unipus.cn"


def main():
    js_dir = RECON_DUMP / "auth_js"
    js_dir.mkdir(parents=True, exist_ok=True)
    pw, ctx, page = open_browser(headless=True)
    cookies = ctx.cookies()
    # 从 service cookie 解出 school_id
    school_id = ""
    for c in cookies:
        if c["name"] == "service":
            m = re.search(r"school_id%3[dD](\d+)", unquote(c["value"]))
            if m:
                school_id = m.group(1)
    print(f"[diag2] school_id = {school_id or '(未取到,用空)'}")
    if not school_id:
        for c in cookies:
            if "school" in c["name"].lower() or "school" in (c.get("value", "")[:60] if c.get("value") else ""):
                print(f"  候选: {c['name']} = {c['value'][:80]}")
    items = []
    page.on("response", lambda r: items.append(
        {"url": r.url, "status": r.status, "ct": (r.headers or {}).get("content-type", "")}))

    url = f"{BASE_A}/toBingdingStu?school_id={school_id}"
    page.goto(url, wait_until="networkidle", timeout=60000)
    page.wait_for_timeout(4000)
    html = page.content()
    (RECON_DUMP / "bindingStu.html").write_text(html, encoding="utf-8")
    print(f"[diag2] {url}")
    print(f"[diag2] HTML {len(html)}B → recon_dump/bindingStu.html")

    # 表单结构
    forms = page.evaluate("""() => Array.from(document.querySelectorAll('form,input,button,a')).map(e => ({
        tag: e.tagName, type: e.type || '', name: e.name || '', id: e.id || '',
        cls: (e.className || '').toString().slice(0, 60),
        text: (e.tagName === 'INPUT' ? e.value : (e.innerText || '')).slice(0, 40),
        action: e.action || ''
    }))""")
    print("[diag2] 页面元素:")
    for f in forms[:40]:
        print("   ", json.dumps(f, ensure_ascii=False))

    # JS 文件
    srcs = re.findall(r'<script[^>]+src="([^"]+)"', html)
    import requests
    sess = requests.Session()
    sess.headers["User-Agent"] = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130.0.0.0 Safari/537.36"
    for s in srcs:
        u2 = s if s.startswith("http") else f"{BASE_A}{'' if s.startswith('/') else '/'}{s}"
        name = re.sub(r"[^A-Za-z0-9._-]", "_", u2.split("/")[-1].split("?")[0])[:70]
        try:
            r = sess.get(u2, timeout=20)
            (js_dir / name).write_bytes(r.content)
            print(f"  [js] {name} ({len(r.content)}B)")
        except Exception as e:
            print(f"  [js!] {u2[:80]}: {e}")
    inline = "\n".join(re.findall(r"<script(?![^>]*src)[^>]*>(.*?)</script>", html, re.S))
    (RECON_DUMP / "bindingStu_inline.js").write_text(inline, encoding="utf-8")
    print("[diag2] inline JS 关键行(ajax/url/submit):")
    for m in re.finditer(r"[^\n]*(ajax|url\s*[:=]|submit|post|get\()[^\n]*", inline, re.I):
        line = m.group(0).strip()[:160]
        if line:
            print("   ", line)
    (RECON_DUMP / "bindingStu_capture.json").write_text(
        json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    ctx.close()
    pw.stop()


if __name__ == "__main__":
    main()
