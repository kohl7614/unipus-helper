#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用常驻浏览器里的 CAS TGC 换新 ticket → 完成 u.unipus.cn 登录 → 拿 openid。"""
import json
import re
import time

import requests

from uc_browser import open_browser, release_browser

SERVICE = "https://u.unipus.cn/user/comm/login?school_id=10069"


def main():
    pw, ctx, page = open_browser()
    cookies = ctx.cookies()
    release_browser(pw)
    s = requests.Session()
    s.headers["User-Agent"] = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                               "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36")
    tgcs = [c for c in cookies if "sso.unipus.cn" in (c.get("domain") or "")]
    print(f"sso 域 cookie: {[c['name'] for c in tgcs]}")
    for c in tgcs:
        s.cookies.set(c["name"], c["value"], domain=c["domain"].lstrip("."), path=c.get("path", "/"))
    if not any(c["name"] == "TGC" for c in tgcs):
        print("[!] 没有 TGC(CAS 票根)——浏览器会话里没有 SSO 全局票根。")
        return 1
    # 1. TGC 换 ticket
    r = s.get("https://sso.unipus.cn/sso/login", params={"service": SERVICE},
              allow_redirects=False, timeout=20)
    print(f"[sso/login] HTTP {r.status_code}")
    loc = r.headers.get("Location", "")
    print(f"  Location: {loc[:150]}")
    m = re.search(r"ticket=([^&]+)", loc)
    if not m:
        # 可能返回了登录页 HTML(TGC 失效)
        body = r.text[:300].replace("\n", " ")
        print(f"  [!] 无 ticket,响应体: {body}")
        return 2
    ticket = m.group(1)
    print(f"  ticket: {ticket[:40]}...")
    # 2. ticket 完成 u.unipus.cn 登录
    r2 = s.get("https://u.unipus.cn/user/comm/login",
               params={"school_id": "10069", "ticket": ticket},
               allow_redirects=False, timeout=20)
    print(f"[comm/login] HTTP {r2.status_code} → {r2.headers.get('Location', '')[:100]}")
    # 跟随跳转链到 newIndex
    r3 = s.get("https://u.unipus.cn/newIndex?school_id=10069", timeout=20)
    print(f"[newIndex] HTTP {r3.status_code} len={len(r3.text)}")
    # 3. 检查登录态:cookie 里现在应该有全套(ucamUserToken 等)
    names = [c.name for c in s.cookies]
    print(f"  cookies: {names[:20]}")
    tok = [c.value for c in s.cookies if c.name == "ucamUserToken"]
    print(f"  ucamUserToken: {tok[0][:16] if tok else '(无)'}...")
    # 4. set_token 试试
    r4 = s.get("https://u.unipus.cn/user/data/getToken", params={"_": int(time.time()*1000)},
               headers={"X-Requested-With": "XMLHttpRequest"}, timeout=20)
    try:
        tok2 = r4.json().get("token")
        print(f"[getToken] token={str(tok2)[:30]}")
    except Exception:
        print(f"[getToken] HTML({len(r4.text)}B) —— 仍被拦")
    # 5. user/student 状态
    r5 = s.get("https://u.unipus.cn/user/student", timeout=20, allow_redirects=False)
    print(f"[user/student] HTTP {r5.status_code} → {r5.headers.get('Location', '')[:80]}")
    return 0


if __name__ == "__main__":
    main()
