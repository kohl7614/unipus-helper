#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""拉 studentContent.json 全文,搜题目结构(questionId/选项/答案字段)。"""
import json
import re

from uc_browser import open_browser, release_browser


def hunt(obj, path="", found=None):
    """递归搜题目相关键。"""
    if found is None:
        found = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if re.search(r"question|answer|choice|option|correct|stem|score|judge", k, re.I):
                found.append((path + "/" + k, str(v)[:120]))
            hunt(v, path + "/" + k, found)
    elif isinstance(obj, list):
        for i, v in enumerate(obj[:30]):
            hunt(v, f"{path}[{i}]", found)
    return found


def main():
    pw, ctx, page = open_browser()
    ipub = next((f for f in page.frames if "ipub.unipus.cn" in f.url), None)
    if ipub is None:
        print("[!] 无 ipub iframe")
        release_browser(pw)
        return 1
    url = ipub.evaluate("() => location.href")
    print(f"[iframe URL] {url[:130]}")
    m = re.search(r"(https://ipub\.cdn\.unipus\.cn/[^\"']+)studentContent\.json", url)
    # 直接在 iframe 里 fetch 当前章节的 studentContent(从抓包已知 URL 形态)
    r = ipub.evaluate(
        """async () => {
            const resp = await fetch(location.href.replace(/chapter\\/[^?]+/, '') , {credentials: 'include'}).catch(e => null);
            // 用页面已知的 studentContent URL 模式,从 performance entries 找
            const entries = performance.getEntriesByType('resource').map(e => e.name).filter(u => u.includes('studentContent'));
            return {entries: entries.slice(0, 5)};
        }"""
    )
    print("[studentContent URL 候选]", r.get("entries"))
    entries = r.get("entries") or []
    if entries:
        full = ipub.evaluate(
            """async (u) => {
                const resp = await fetch(u, {credentials: 'include'});
                return await resp.text();
            }""",
            entries[-1])
        print(f"[studentContent] {len(full)}B")
        data = json.loads(full)
        open("docs/studentContent_u1g16.json", "w", encoding="utf-8").write(
            json.dumps(data, ensure_ascii=False, indent=1))
        found = hunt(data)
        print(f"[题目相关键] {len(found)} 处(前 25):")
        for p, v in found[:25]:
            print(f"  {p} = {v[:110]}")
    release_browser(pw)


if __name__ == "__main__":
    main()
