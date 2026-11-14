#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""多视图扫描:遍历 U1 全部合法视图,统计每视图渲染的题型+完成状态。"""
import json
import time

from uc_browser import open_browser, release_browser

CID = "course-v3:8d1e3b52700416e+cjyyzhstsjc+20260622"

SCAN_JS = r"""() => {
    const boxes = [];
    document.querySelectorAll('[class*="answer_questionBox"]').forEach((b, i) => {
        const qel = b.querySelector('[data-ipublish-question-type]');
        const ptype = qel ? qel.getAttribute('data-ipublish-question-type') : '?';
        const stemEl = b.querySelector('[class*="question-stem"]');
        const stem = (stemEl && stemEl.innerText || '').trim().slice(0, 60).replace(/\s+/g, ' ');
        const blk = b.closest('[class*="questionBlockNode"]');
        const done = blk ? Array.from(blk.querySelectorAll('*')).some(
            e => (e.innerText || '').trim() === '重新作答' && e.offsetParent !== null) : false;
        boxes.push({i, ptype, stem, done});
    });
    return boxes;
}"""

VIEWS = [
    "u1/u1g15/u1g16", "u1/u1g15/u1g18", "u1/u1g15/u1g20",
    "u1/u1g27/u1g28", "u1/u1g27/u1g30",
    "u1/u1g34/u1g35/u1g36/u1g37/u1g38",
    "u1/u1g34/u1g35/u1g41", "u1/u1g34/u1g35/u1g46",
    "u1/u1g48",
    "u1/u1g1/u1g2", "u1/u1g4/u1g50", "u1/u1g11/u1g12/u1g13/u1g53",
]


def main():
    pw, ctx, page = open_browser()
    player = next((p for p in ctx.pages if "_ipublishpc_default" in p.url), None)
    results = {}
    for v in VIEWS:
        player.evaluate("(h) => { location.hash = h; }", f"#/{CID}/courseware/{v}")
        time.sleep(9)
        player.evaluate(
            "() => document.querySelectorAll('.ant-modal-wrap,.ant-modal,.ant-modal-mask,[class*=modal]').forEach(e=>e.style.display='none')")
        ipub = next((f for f in player.frames if "ipub.unipus.cn" in f.url), None)
        if ipub is None:
            print(f"{v}: (无 ipub)")
            continue
        for _ in range(12):
            ipub.evaluate("() => window.scrollBy(0, 1600)")
            time.sleep(0.4)
        ipub.evaluate("() => window.scrollTo(0, 0)")
        time.sleep(0.8)
        try:
            boxes = ipub.evaluate(SCAN_JS)
        except Exception as e:
            print(f"{v}: (读取失败 {str(e)[:40]})")
            continue
        from collections import Counter
        c = Counter((b["ptype"], "done" if b["done"] else "pending") for b in boxes)
        results[v] = boxes
        summary = ", ".join(f"{t}:{n}({'✓' if s=='done' else '✗'})" for (t, s), n in sorted(c.items()))
        print(f"{v}: box={len(boxes)} → {summary}")
    with open("docs/view_type_map.json", "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    print("\n→ docs/view_type_map.json")
    release_browser(pw)


if __name__ == "__main__":
    main()
