#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""核对已提交 block 的平台判分:answer/list 带 token 头 → score + correctAnswers。"""
import json
import time

from uc_browser import open_browser, release_browser

CID = "course-v3:8d1e3b52700416e+cjyyzhstsjc+20260622"

FETCH_JS = r"""async (tok) => {
    const h = {Authorization: tok.auth, 'X-Annotator-Auth-Token': tok.annotator};
    const out = {answerLists: [], questionIds: []};
    // 1. performance entries 里的 answer/list URL(含 questionId 参数)
    const entries = performance.getEntriesByType('resource')
        .map(e => e.name).filter(u => u.includes('answer/list'));
    for (const u of entries.slice(-6)) {
        try {
            const r = await fetch(u, {credentials: 'include', headers: h});
            const t = await r.text();
            out.answerLists.push({url: u.slice(0, 140), status: r.status, body: t.slice(0, 500)});
        } catch (e) {
            out.answerLists.push({url: u.slice(0, 140), err: String(e).slice(0, 60)});
        }
    }
    return out;
}"""


def main():
    tok = json.loads(open("docs/tokens_live.json", encoding="utf-8").read())
    pw, ctx, page = open_browser()
    player = next((p for p in ctx.pages if "_ipublishpc_default" in p.url), None)
    if player is None:
        print("[!] 无播放器页")
        release_browser(pw)
        return 1
    # 导航到 u1g3(已提交的 block 所在视图)
    player.evaluate("(h) => { location.hash = h; }",
                    f"#/{CID}/courseware/u1/u1g3")
    time.sleep(10)
    player.evaluate(
        "() => document.querySelectorAll('.ant-modal-wrap,.ant-modal,.ant-modal-mask,[class*=modal]').forEach(e=>e.style.display='none')")
    ipub = next((f for f in player.frames if "ipub.unipus.cn" in f.url), None)
    for _ in range(6):
        ipub.evaluate("() => window.scrollBy(0, 1500)")
        time.sleep(0.5)
    r = ipub.evaluate(FETCH_JS, tok)
    for a in r["answerLists"]:
        print(f"[{a.get('status', a.get('err'))}] {a.get('url', '')[:110]}")
        print("   ", a.get("body", "")[:350])
        print()
    release_browser(pw)


if __name__ == "__main__":
    main()
