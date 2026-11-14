#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""目录点击导航:模拟用户点左侧目录树条目,逐视图扫描题型+状态。"""
import json
import time

from uc_browser import open_browser, release_browser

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

TARGETS = ["Task 2", "Task 3", "Group discussion", "Discuss and organize ideas",
           "Present ideas", "Wrapping up", "Get ideas"]


def click_menu(player, label, nth=0):
    """点击主 frame 目录树里的指定文本条目。"""
    js = """(args) => {
        const els = Array.from(document.querySelectorAll('a,span,div,li,p'))
            .filter(e => e.offsetParent !== null && (e.innerText || '').trim() === args.label);
        if (els.length <= args.nth) return 'not-found(' + els.length + ')';
        els[args.nth].click();
        return 'clicked:' + args.label + '#' + args.nth;
    }"""
    return player.evaluate(js, {"label": label, "nth": nth})


def main():
    pw, ctx, page = open_browser()
    player = next((p for p in ctx.pages if "_ipublishpc_default" in p.url), None)
    all_boxes = {}   # stem → {ptype, done, view}
    for label in TARGETS:
        r = click_menu(player, label)
        print(f"[menu] {label} → {r}")
        time.sleep(9)
        player.evaluate(
            "() => document.querySelectorAll('.ant-modal-wrap,.ant-modal,.ant-modal-mask,[class*=modal]').forEach(e=>e.style.display='none')")
        ipub = next((f for f in player.frames if "ipub.unipus.cn" in f.url), None)
        if ipub is None:
            print("  (无 ipub)")
            continue
        for _ in range(12):
            ipub.evaluate("() => window.scrollBy(0, 1600)")
            time.sleep(0.4)
        ipub.evaluate("() => window.scrollTo(0, 0)")
        time.sleep(0.8)
        try:
            boxes = ipub.evaluate(SCAN_JS)
        except Exception as e:
            print(f"  (读取失败 {str(e)[:40]})")
            continue
        new = 0
        for b in boxes:
            key = b["stem"][:50] or f"{b['ptype']}#{b['i']}"
            if key not in all_boxes:
                all_boxes[key] = {**b, "view": label}
                new += 1
        done = sum(1 for b in boxes if b["done"])
        print(f"  box={len(boxes)} done={done} 新题型新增={new}")
    # 汇总
    from collections import Counter
    c = Counter((v["ptype"], "done" if v["done"] else "pending") for v in all_boxes.values())
    print(f"\n=== 去重后全部题目 {len(all_boxes)} ===")
    for (t, s), n in sorted(c.items()):
        print(f"  {t} [{s}]: {n}")
    pending = [(k, v) for k, v in all_boxes.items() if not v["done"]]
    print(f"\n待处理 {len(pending)}:")
    for k, v in pending[:20]:
        print(f"  [{v['ptype']}] ({v['view']}) {k[:60]}")
    with open("docs/all_questions_map.json", "w", encoding="utf-8") as f:
        json.dump(all_boxes, f, ensure_ascii=False, indent=1)
    print("→ docs/all_questions_map.json")
    release_browser(pw)


if __name__ == "__main__":
    main()
