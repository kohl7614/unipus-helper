#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""遍历 unit1 全部叶子,建立 节点→题型分布 映射(docs/node_types.json)。"""
import json
import re
import time

from uc_browser import open_browser, release_browser

CID = "course-v3:8d1e3b52700416e+cjyyzhstsjc+20260622"

SCAN_JS = r"""() => {
    const boxes = document.querySelectorAll('[class*="answer_questionBox"]');
    const types = {};
    boxes.forEach(b => {
        const qel = b.querySelector('[data-ipublish-question-type]');
        const t = qel ? qel.getAttribute('data-ipublish-question-type') : '?';
        types[t] = (types[t] || 0) + 1;
    });
    return types;
}"""


def collect_leaves(node, path, out):
    kids = node.get("children") or []
    nid = node.get("id")
    if not kids or len(path) >= 3:
        out.append({"leaf": nid, "path": "/".join(path + (nid,)),
                    "name": re.sub("<[^>]+>", "", node.get("name") or "")[:40]})
        return
    for k in kids:
        collect_leaves(k, path + (nid,), out)


def main():
    course = json.loads(open("docs/course_full.json", encoding="utf-8").read())
    pw, ctx, page = open_browser()
    player = next((p for p in ctx.pages if "_ipublishpc_default" in p.url), None)
    if player is None:
        print("[!] 无播放器页")
        release_browser(pw)
        return 1
    player.evaluate(
        "() => document.querySelectorAll('.ant-modal-wrap,.ant-modal,.ant-modal-mask,[class*=modal]').forEach(e=>e.style.display='none')")
    mapping = []
    leaves = []
    for u in course["units"][:1]:   # unit 1
        collect_leaves(u, (u["id"],), leaves)
    print(f"u1 叶子 {len(leaves)} 个,开始扫描……")
    for lf in leaves:
        player.evaluate("(h) => { location.hash = h; }", f"#/{CID}/courseware/{lf['path']}")
        time.sleep(7)
        ipub = next((f for f in player.frames if "ipub.unipus.cn" in f.url), None)
        types = {}
        if ipub:
            try:
                types = ipub.evaluate(SCAN_JS)
            except Exception as e:
                types = {"err": str(e)[:60]}
        # 有题目的节点才记录
        interesting = {k: v for k, v in types.items() if k not in ("?",) and
                       not k.startswith("true_false") or sum(types.values()) > 0}
        mapping.append({**lf, "types": types})
        nz = {k: v for k, v in types.items() if v}
        print(f"  {lf['leaf']} [{lf['name'][:30]}] → {json.dumps(nz, ensure_ascii=False) if nz else '(无题)'}")
    with open("docs/node_types.json", "w", encoding="utf-8") as f:
        json.dump(mapping, f, ensure_ascii=False, indent=1)
    print(f"→ docs/node_types.json({len(mapping)} 节点)")
    release_browser(pw)


if __name__ == "__main__":
    main()
