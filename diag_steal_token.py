#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""route 拦截页面请求拿 token → 页面内 fetch 带token验证 → 200 则写入 tokens.json。"""
import json
import time

from uc_browser import open_browser, release_browser
from uc_common import RECON_DUMP

CID = "course-v3:8d1e3b52700416e+cjyyzhstsjc+20260622"
OPEN_ID = "be8362d608d149c6a351e09109e6e14b"


def main():
    pw, ctx, page = open_browser()
    player = next((p for p in ctx.pages if "_ipublishpc_default" in p.url), None)
    token = {}

    reqs = []

    def on_req(req):
        if "course_progress" in req.url or "unipusio" in req.url or "readingtime" in req.url:
            reqs.append(req)

    player.on("request", on_req)
    print("[reload] 抓取页面实际 token……")
    try:
        player.reload(wait_until="domcontentloaded", timeout=60000)
    except Exception as e:
        print(f"[reload] {e}")
    for _ in range(30):
        time.sleep(1)
        for req in reqs:
            try:
                h = req.all_headers()
            except Exception:
                continue
            a, x = h.get("authorization", ""), h.get("x-annotator-auth-token", "")
            if a and x and a.startswith("eyJ"):
                token["auth"] = a
                token["annotator"] = x
                break
        if "auth" in token:
            break
    if "auth" not in token:
        print("[!] 没抓到 token(页面可能没有发起带 token 的请求)")
        release_browser(pw)
        return 1
    print(f"[token] auth={token['auth'][:40]}... annotator={token['annotator'][:40]}...")
    # 页面内 fetch 带 token
    JS = '''async (tok) => {
        const cid = COURSE_ID, oid = OPEN_ID;
        const h = {Authorization: tok.auth, 'X-Annotator-Auth-Token': tok.annotator};
        const url = '/course/api/v2/course_progress/' + cid + '/u1/' + oid + '/default';
        const r = await fetch(url, {credentials: 'include', headers: h});
        const body = await r.text();
        let leafSummary = '';
        try {
            const leafs = JSON.parse(body).rt.leafs;
            leafSummary = JSON.stringify(Object.fromEntries(
                Object.entries(leafs).map(([k, v]) => [k, {d: v.duration, pass: v.state.pass}])));
        } catch (e) { leafSummary = body.slice(0, 150); }
        return {status: r.status, leafSummary};
    }'''
    js = JS.replace("COURSE_ID", json.dumps(CID)).replace("OPEN_ID", json.dumps(OPEN_ID))
    r = player.evaluate(js, token)
    print(f"[页面内 fetch+token] status={r['status']}")
    print(f"    {str(r['leafSummary'])[:400]}")
    with open("docs/tokens_live.json", "w", encoding="utf-8") as f:
        json.dump({**token, "saved_at": time.strftime("%Y-%m-%d %H:%M:%S")}, f, indent=1)
    print("→ docs/tokens_live.json")
    release_browser(pw)
    return 0 if r["status"] == 200 else 1


if __name__ == "__main__":
    main()
