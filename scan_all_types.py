#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全题型状态扫描:枚举当前视图全部 box 的题型+完成状态(重新作答=已判分)。"""
import json
import sys
import time

from uc_browser import open_browser, release_browser
from uc_common import load_config
from uc_study import build_leaves

CID = "course-v3:8d1e3b52700416e+cjyyzhstsjc+20260622"

SCAN_JS = r"""() => {
    // 滚到底触发懒加载由调用方处理;这里枚举当前文档全部 box
    const out = [];
    document.querySelectorAll('[class*="answer_questionBox"]').forEach((b, i) => {
        const qel = b.querySelector('[data-ipublish-question-type]');
        const ptype = qel ? qel.getAttribute('data-ipublish-question-type') : '?';
        const stemEl = b.querySelector('[class*="question-stem"]');
        const stem = (stemEl && stemEl.innerText || '').trim().slice(0, 70).replace(/\s+/g, ' ');
        const blk = b.closest('[class*="questionBlockNode"]');
        const done = blk ? Array.from(blk.querySelectorAll('*')).some(
            e => (e.innerText || '').trim() === '重新作答' && e.offsetParent !== null) : false;
        const hasSubmit = blk ? Array.from(blk.querySelectorAll('*')).some(
            e => (e.innerText || '').trim() === '提交' && e.offsetParent !== null) : false;
        out.push({i, ptype, stem, done, hasSubmit});
    });
    const typeCount = {};
    document.querySelectorAll('[data-ipublish-question-type]').forEach(e => {
        const t = e.getAttribute('data-ipublish-question-type');
        typeCount[t] = (typeCount[t] || 0) + 1;
    });
    return {boxes: out, docTypes: typeCount, hash: location.hash.slice(-70)};
}"""


def main():
    cfg = load_config()
    tok = json.loads(open("docs/tokens_live.json", encoding="utf-8").read())
    pw, ctx, page = open_browser()
    player = next((p for p in ctx.pages if "_ipublishpc_default" in p.url), None)
    if player is None:
        print("[!] 无播放器页")
        release_browser(pw)
        return 1
    ipub = next((f for f in player.frames if "ipub.unipus.cn" in f.url), None)
    if ipub is None:
        print("[!] 无 ipub iframe")
        release_browser(pw)
        return 1
    # 视口:先回到已知好视图(用户验证过的 5 段),再导航目标(防 SPA 状态残留)
    target = sys.argv[1] if len(sys.argv) > 1 else "u1/u1g15/u1g16"
    player.evaluate("(h) => { location.hash = h; }",
                    f"#/{CID}/courseware/u1/u1g34/u1g35/u1g36/u1g37/u1g38")
    time.sleep(10)
    player.evaluate("(h) => { location.hash = h; }", f"#/{CID}/courseware/{target}")
    time.sleep(10)
    player.evaluate(
        "() => document.querySelectorAll('.ant-modal-wrap,.ant-modal,.ant-modal-mask,[class*=modal]').forEach(e=>e.style.display='none')")
    # hash 导航后 iframe 重建,重新解析 frame 引用
    ipub = next((f for f in player.frames if "ipub.unipus.cn" in f.url), None)
    if ipub is None:
        print("[!] 导航后 ipub 丢失")
        release_browser(pw)
        return 1
    for _ in range(14):
        ipub.evaluate("() => window.scrollBy(0, 1600)")
        time.sleep(0.5)
    ipub.evaluate("() => window.scrollTo(0, 0)")
    time.sleep(1)
    r = ipub.evaluate(SCAN_JS)
    print(f"视图 {target} → box {len(r['boxes'])} 个")
    print(f"文档题型分布: {json.dumps(r['docTypes'], ensure_ascii=False)}")
    print()
    from collections import Counter
    byType = Counter()
    for b in r["boxes"]:
        byType[(b["ptype"], "done" if b["done"] else ("待提交" if b["hasSubmit"] else "无按钮"))] += 1
        if not b["done"]:
            print(f"  未完成 box#{b['i']} [{b['ptype']}] submit={'有' if b['hasSubmit'] else '无'}: {b['stem'][:55]}")
    print()
    for (t, st), n in sorted(byType.items()):
        print(f"  {t} [{st}]: {n}")
    release_browser(pw)


if __name__ == "__main__":
    main()
