#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""页面内 fetch 完整课程结构+进度(不截断),落盘 docs/course_tree.json。"""
import json
import re

from uc_browser import open_browser, release_browser

CID = "course-v3:8d1e3b52700416e+cjyyzhstsjc+20260622"
OPEN_ID = "be8362d608d149c6a351e09109e6e14b"


def strip_html(s):
    return re.sub(r"<[^>]+>", "", s or "").strip()


def main():
    pw, ctx, page = open_browser()
    player = next((p for p in ctx.pages if "_ipublishpc_default" in p.url), None)
    if player is None:
        print("[!] 无播放器页")
        release_browser(pw)
        return 1
    r = player.evaluate(
        f"""async () => {{
            const out = {{}};
            out.course = await (await fetch('/course/api/course/{CID}/default', {{credentials:'include'}})).text();
            out.u1 = await (await fetch('/course/api/v2/course_progress/{CID}/u1/{OPEN_ID}/default', {{credentials:'include'}})).text();
            return out;
        }}"""
    )
    release_browser(pw)
    course = json.loads(json.loads(r["course"])["course"])
    units = course.get("units") or []
    print(f"units: {len(units)}")
    tree = []
    for u in units:
        secs = []
        for k in u.get("children") or []:
            secs.append({"id": k.get("id"), "url": k.get("url"), "role": k.get("role"),
                         "name": strip_html(k.get("name"))[:60]})
        tree.append({"unit": u.get("id"), "name": strip_html(u.get("name"))[:50],
                     "caption": strip_html(u.get("caption"))[:30], "children": secs})
    with open("docs/course_tree.json", "w", encoding="utf-8") as f:
        json.dump({"course_id": CID, "open_id": OPEN_ID, "units": tree}, f,
                  ensure_ascii=False, indent=1)
    print(f"→ docs/course_tree.json(共 {sum(len(t['children']) for t in tree)} 个子节点)")
    for t in tree[:14]:
        print(f"  {t['unit']} {t['name']}  children={len(t['children'])}")
        for s in t["children"][:6]:
            print(f"      {s['id']} [{s['role']}] {s['name'][:40]}")
    # u1 leafs 状态
    u1 = json.loads(r["u1"])["rt"]
    leafs = u1.get("leafs") or {}
    print(f"\nu1 leafs: {len(leafs)}")
    for k, v in list(leafs.items())[:8]:
        st = v.get("state") or {}
        print(f"  {k}: duration={v.get('duration')} pass={st.get('pass')} required={(v.get('strategies') or {}).get('required')}")
    with open("docs/u1_leafs.json", "w", encoding="utf-8") as f:
        json.dump(leafs, f, ensure_ascii=False, indent=1)
    print("→ docs/u1_leafs.json")


if __name__ == "__main__":
    main()
