#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""探针口语/录音题:导航 u1g53(个人陈述)与 Speaking out 节点,看题型属性与组件结构。"""
import json
import time

from uc_browser import open_browser, release_browser

CID = "course-v3:8d1e3b52700416e+cjyyzhstsjc+20260622"

NAV_JS = r"""(h) => { location.hash = h; }"""
PROBE_JS = r"""() => {
    document.querySelectorAll('.ant-modal-wrap,.ant-modal,.ant-modal-mask,[class*=modal]').forEach(e=>e.style.display='none');
    const types = {};
    document.querySelectorAll('[data-ipublish-question-type]').forEach(e => {
        const t = e.getAttribute('data-ipublish-question-type');
        types[t] = (types[t] || 0) + 1;
    });
    // 找录音相关组件
    const audioEls = Array.from(document.querySelectorAll('[class*="record"],[class*="audio"],[class*="speak"],[class*="oral"],[class*="media-upload"],[class*="upload"],[class*="microphone"]'))
        .map(e => ({tag: e.tagName, cls: (e.className||'').toString().slice(0,60), txt: (e.innerText||'').slice(0,30).replace(/\s+/g,' ')})).slice(0, 14);
    const boxCount = document.querySelectorAll('[class*="answer_questionBox"]').length;
    const bodyHint = (document.body.innerText||'').slice(0, 200).replace(/\s+/g, ' ');
    return {types, boxCount, audioEls, bodyHint};
}"""


def probe(player, path):
    player.evaluate(NAV_JS, f"#/{CID}/courseware/{path}")
    time.sleep(10)
    ipub = next((f for f in player.frames if "ipub.unipus.cn" in f.url), None)
    if ipub is None:
        print(f"  [{path}] 无 ipub iframe")
        return
    try:
        r = ipub.evaluate(PROBE_JS)
        print(f"=== {path} ===")
        print(f"  题型分布: {json.dumps(r['types'], ensure_ascii=False)}")
        print(f"  boxCount={r['boxCount']}")
        print(f"  页面: {r['bodyHint'][:120]}")
        for e in r["audioEls"][:8]:
            print(f"    [{e['tag']}] {e['cls']} | {e['txt']}")
    except Exception as e:
        print(f"  [{path}] 读取失败: {str(e)[:80]}")


def main():
    pw, ctx, page = open_browser()
    player = next((p for p in ctx.pages if "_ipublishpc_default" in p.url), None)
    if player is None:
        print("[!] 无播放器页(先打开课程页点开始学习)")
        release_browser(pw)
        return 1
    probe(player, "u1/u1g13/u1g53")
    probe(player, "u1/u1g34/u1g35/u1g46")
    probe(player, "u1/u1g11/u1g12")   # 教材阅读节点对照
    release_browser(pw)


if __name__ == "__main__":
    main()
