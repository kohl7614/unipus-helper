#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""捕获页面原生 answer/list 响应(含判分/correctAnswers),回填 answers.json。"""
import json
import re
import time

from uc_browser import open_browser, release_browser
from uc_common import DOCS

CID = "course-v3:8d1e3b52700416e+cjyyzhstsjc+20260622"


def main():
    pw, ctx, page = open_browser()
    player = next((p for p in ctx.pages if "_ipublishpc_default" in p.url), None)
    if player is None:
        print("[!] 无播放器页")
        release_browser(pw)
        return 1
    captured = []

    def on_resp(resp):
        try:
            if "answer/list" in resp.url:
                captured.append({"url": resp.url[:160], "body": resp.text()})
        except Exception:
            pass

    player.on("response", on_resp)
    # 导航到 u1g3(已提交题目所在视图)——页面原生会逐题调 answer/list
    player.evaluate("(h) => { location.hash = h; }", f"#/{CID}/courseware/u1/u1g15/u1g16")
    time.sleep(12)
    # 滚动触发懒加载
    ipub = next((f for f in player.frames if "ipub.unipus.cn" in f.url), None)
    if ipub:
        for _ in range(8):
            ipub.evaluate("() => window.scrollBy(0, 1500)")
            time.sleep(0.6)
    time.sleep(5)
    print(f"[捕获 answer/list] {len(captured)} 条")
    scored = 0
    try:
        answers = json.loads((DOCS / "answers.json").read_text(encoding="utf-8"))
    except Exception:
        answers = {}
    for c in captured:
        try:
            j = json.loads(c["body"])
            d = j.get("data") or {}
            score = d.get("score")
            ca = d.get("correctAnswers")
            ua = d.get("userAnswersResult")
            if score is not None or ca:
                scored += 1
                print(f"  [✓score={score}] correct={json.dumps(ca, ensure_ascii=False)[:180]}")
                print(f"      user={json.dumps(ua, ensure_ascii=False)[:120]}")
        except Exception as e:
            print(f"  解析失败: {str(e)[:60]} {c['body'][:100]}")
    with open(DOCS / "captured_scores.json", "w", encoding="utf-8") as f:
        json.dump(captured, f, ensure_ascii=False, indent=1)
    print(f"[完成] {len(captured)} 条捕获,其中已判分 {scored} → docs/captured_scores.json")
    release_browser(pw)


if __name__ == "__main__":
    main()
