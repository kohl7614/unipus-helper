#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""逐节点诊断 oral 元素分布:存在数/可见数/组件可见数。"""
import json
import re
import time

from uc_browser import open_browser, release_browser

CID = "course-v3:8d1e3b52700416e+cjyyzhstsjc+20260622"

SCAN_JS = r"""() => {
    const els = Array.from(document.querySelectorAll('[data-ipublish-question-type="oral_personal_state"]'));
    let visibleEls = 0, compVisible = 0, compCount = 0;
    els.forEach(el => {
        if (el.offsetParent !== null) visibleEls++;
        const comp = el.closest('[class*="oral-personal-state"]');
        if (comp) { compCount++; if (comp.offsetParent !== null) compVisible++; }
    });
    const boxes = document.querySelectorAll('[class*="answer_questionBox"]').length;
    return {total: els.length, visibleEls, compCount, compVisible, boxes};
}"""


def main():
    course = json.loads(open("docs/course_full.json", encoding="utf-8").read())
    pw, ctx, page = open_browser()
    player = next((p for p in ctx.pages if "_ipublishpc_default" in p.url), None)
    all_nodes = []
    def walk(node, path):
        kids = node.get("children") or []
        all_nodes.append({"path": "/".join(path),
                          "name": re.sub("<[^>]+>", "", node.get("name") or "")[:35]})
        for k in kids:
            walk(k, path + (k["id"],))
    for u in course["units"][:1]:
        walk(u, (u["id"],))
    player.evaluate(
        "() => document.querySelectorAll('.ant-modal-wrap,.ant-modal,.ant-modal-mask,[class*=modal]').forEach(e=>e.style.display='none')")
    print(f"扫描 {len(all_nodes)} 节点(不 reload,纯导航):")
    for n in all_nodes:
        player.evaluate("(h) => { location.hash = h; }", f"#/{CID}/courseware/{n['path']}")
        time.sleep(6)
        # 关弹窗 + 滚动
        player.evaluate(
            "() => document.querySelectorAll('.ant-modal-wrap,.ant-modal,.ant-modal-mask,[class*=modal]').forEach(e=>e.style.display='none')")
        ipub = next((f for f in player.frames if "ipub.unipus.cn" in f.url), None)
        if ipub is None:
            print(f"  {n['path'][:40]} (无ipub)")
            continue
        for _ in range(6):
            ipub.evaluate("() => window.scrollBy(0, 1500)")
            time.sleep(0.4)
        try:
            r = ipub.evaluate(SCAN_JS)
        except Exception as e:
            r = {"err": str(e)[:50]}
        if r.get("total"):
            print(f"  ★ {n['path'][:45]} [{n['name'][:28]}] total={r['total']} vis={r['visibleEls']} compVis={r['compVisible']} boxes={r['boxes']}")
        else:
            print(f"  {n['path'][:45]} [{n['name'][:28]}] boxes={r.get('boxes')}")
    release_browser(pw)


if __name__ == "__main__":
    main()
