#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""8 分钟观察:duration_time 增长曲线 + 周期心跳请求 + 模拟阅读滚动。"""
import json
import time

from uc_browser import open_browser, release_browser, ResponseCapture
from uc_common import RECON_DUMP

CID = "course-v3:8d1e3b52700416e+cjyyzhstsjc+20260622"
OPEN_ID = "be8362d608d149c6a351e09109e6e14b"
WATCH = ("readingtime", "heartbeat", "progress", "record", "duration",
         "userActivities", "unipusio", "sync", "learn", "report", "ipub")


def main():
    tok = json.loads(open("docs/tokens_live.json", encoding="utf-8").read())
    pw, ctx, page = open_browser()
    player = next((p for p in ctx.pages if "_ipublishpc_default" in p.url), None)
    ipub = next((f for f in player.frames if "ipub.unipus.cn" in f.url), None)
    cap = ResponseCapture(keywords=None)
    cap.attach(player)
    JS = '''async (tok) => {
        const h = {Authorization: tok.auth, 'X-Annotator-Auth-Token': tok.annotator};
        const cid = '%s', oid = '%s';
        const out = {};
        for (const unit of ['u1']) {
            const r = await fetch('/course/api/v2/course_progress/' + cid + '/' + unit + '/' + oid + '/default',
                {credentials: 'include', headers: h});
            const j = await r.json();
            const leafs = (j.rt || {}).leafs || {};
            out[unit] = Object.fromEntries(Object.entries(leafs).map(
                ([k, v]) => [k, {d: v.duration || 0, pass: (v.state || {}).pass || 0}]));
        }
        return out;
    }''' % (CID, OPEN_ID)

    def snapshot(tag):
        try:
            r = player.evaluate(JS, tok)
            leaves = r.get("u1", {})
            nz = {k: v for k, v in leaves.items() if v["d"] or v["pass"]}
            print(f"[{tag}] {time.strftime('%H:%M:%S')} u1 有值节点: {json.dumps(nz, ensure_ascii=False)[:400]}")
            return r
        except Exception as e:
            print(f"[{tag}] 读取失败: {str(e)[:100]}")
            return {}

    s0 = snapshot("T0")
    seen_sig = set()
    heartbeats = []
    t0 = time.time()
    rnd = 0
    while time.time() - t0 < 480:
        time.sleep(30)
        rnd += 1
        # 模拟阅读:每轮滚动教材 iframe
        if ipub:
            try:
                ipub.evaluate("() => window.scrollBy(0, 400)")
            except Exception:
                ipub = next((f for f in player.frames if "ipub.unipus.cn" in f.url), None)
        # 记录心跳类请求
        for it in cap.items:
            key = (it["url"], it["ts"])
            if key in seen_sig:
                continue
            seen_sig.add(key)
            u = it["url"].lower()
            if any(k in u for k in WATCH):
                heartbeats.append(it)
                print(f"  [{rnd}] {it['ts'][11:19]} {it['method']:4s} {it['status']} {it['url'][:120]}")
                if it.get("post_data"):
                    print(f"        POST: {it['post_data'][:300]}")
        snapshot(f"T+{int(time.time()-t0)}s")
    cap.save(RECON_DUMP / "duration_watch.json")
    with open(RECON_DUMP / "duration_heartbeats.json", "w", encoding="utf-8") as f:
        json.dump(heartbeats, f, ensure_ascii=False, indent=1)
    print(f"[完成] 心跳类请求 {len(heartbeats)} 条 → recon_dump/duration_heartbeats.json")
    release_browser(pw)


if __name__ == "__main__":
    main()
