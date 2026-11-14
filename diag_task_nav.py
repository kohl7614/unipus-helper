#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""导航到 Task 节点(做题页),抓题目加载链(content→资源→题目 DOM)。"""
import json
import re
import time

from uc_browser import open_browser, release_browser, ResponseCapture
from uc_common import RECON_DUMP

CID = "course-v3:8d1e3b52700416e+cjyyzhstsjc+20260622"


def main():
    tok = json.loads(open("docs/tokens_live.json", encoding="utf-8").read())
    pw, ctx, page = open_browser()
    player = next((p for p in ctx.pages if "_ipublishpc_default" in p.url), None)
    cap = ResponseCapture(keywords=None)
    cap.attach(player)
    base_hash = f"#/{CID}/courseware/u1/u1g15/u1g16"
    print(f"[nav] {base_hash}")
    player.evaluate("(h) => { location.hash = h; }", base_hash)
    player.wait_for_timeout(12000)
    # 关弹窗
    player.evaluate(
        "() => document.querySelectorAll('.ant-modal-wrap,.ant-modal,.ant-modal-mask,[class*=modal]').forEach(e=>e.style.display='none')")
    player.wait_for_timeout(2000)
    print(f"[URL] {player.url[-70:]}")
    # 抓新请求(content/资源)
    cap.save(RECON_DUMP / "task_nav.json")
    print("[新请求(content/资源/题目)]")
    seen = set()
    for it in cap.items:
        u = it["url"]
        if re.search(r"\.(js|css|png|jpg|gif|woff|svg|webp)(\?|$)", u) or "hm." in u:
            continue
        if u in seen:
            continue
        seen.add(u)
        if any(k in u for k in ("content", "question", "exercise", "answer", "resource",
                                "ipub", "media", "cdn", "submit", "task")):
            b = (it.get("body") or "")
            rsp = ""
            if b and b != "<js>" and not b.startswith("<!"):
                rsp = " => " + re.sub(r"\s+", " ", b)[:150]
            print(f"  {it['method']:4s} {it['status']} {u[:130]}{rsp}")
    # 读 DOM:题目文本/选项
    frames = [f for f in player.frames if "ipub" in f.url]
    for f in frames:
        try:
            els = f.evaluate(
                """() => Array.from(document.querySelectorAll('[class*=question],[class*=choice],[class*=option],textarea,input[type=radio],input[type=checkbox],[class*=quiz],[class*=exercise],[class*=task]'))
                    .map(e => ({tag: e.tagName, cls: (e.className||'').toString().slice(0,45),
                                txt: (e.innerText||e.value||'').slice(0,50).replace(/\\n/g,'|')}))
                    .slice(0, 30)""")
            if els:
                print(f"[iframe DOM {f.url[:60]}]")
                for e in els:
                    print("  ", json.dumps(e, ensure_ascii=False))
        except Exception as e:
            print(f"  (frame 读取失败 {str(e)[:60]})")
    release_browser(pw)


if __name__ == "__main__":
    main()
