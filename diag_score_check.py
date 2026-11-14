#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""提交后判分核对:页面 UI 判分标记 + answer/list(correctAnswers)。"""
import json

from uc_browser import open_browser, release_browser

UI_JS = r"""() => {
    const t = document.body.innerText;
    const pat = new RegExp('得分[^\\n]{0,30}|正确率[^\\n]{0,20}|\\d+/\\d+', 'g');
    const scoreHints = (t.match(pat) || []).slice(0, 8);
    const marks = Array.from(document.querySelectorAll('[class*="answer_questionBox"]')).map((b, i) => {
        const ok = b.querySelector('[class*="correct"],[class*="right"],[class*="error"],[class*="wrong"],[class*="success"]');
        return {i, mark: ok ? (ok.className || '').toString().slice(0, 60) : null};
    }).filter(x => x.mark).slice(0, 8);
    return {scoreHints, marks};
}"""

AL_JS = r"""async () => {
    const entries = performance.getEntriesByType('resource')
        .map(e => e.name).filter(u => u.includes('answer/list')).slice(-3);
    const out = [];
    for (const u of entries) {
        try {
            const resp = await fetch(u, {credentials: 'include'});
            out.push(await resp.text());
        } catch (e) {}
    }
    return out;
}"""


def main():
    pw, ctx, page = open_browser()
    player = next((p for p in ctx.pages if "_ipublishpc_default" in p.url), None)
    ipub = next((f for f in player.frames if "ipub.unipus.cn" in f.url), None)
    if ipub is None:
        print("[!] 无 ipub iframe")
        release_browser(pw)
        return 1
    r = ipub.evaluate(UI_JS)
    print("[页面判分提示]", json.dumps(r["scoreHints"], ensure_ascii=False))
    print("[判分标记]", json.dumps(r["marks"], ensure_ascii=False)[:500])
    bodies = ipub.evaluate(AL_JS)
    for b in bodies[:3]:
        print("[answer/list]", b[:300])
    release_browser(pw)


if __name__ == "__main__":
    main()
