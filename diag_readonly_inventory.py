#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""只读盘点:全部视图的题目状态(不点击任何东西)→ 人工操作指南。"""
import json
import time

from uc_browser import open_browser, release_browser

CID = "course-v3:8d1e3b52700416e+cjyyzhstsjc+20260622"

SCAN_JS = r"""() => {
    const out = {byType: {}};
    document.querySelectorAll('[data-ipublish-question-type]').forEach(el => {
        const t = el.getAttribute('data-ipublish-question-type');
        const cont = el.closest('[class*="questionBlockNode"]');
        if (!cont || cont.offsetParent === null && !el.closest('[class*="questionItem"]')) {
            // 只要 DOM 里存在就算(不论视口)
        }
        const done = Array.from((cont || document).querySelectorAll('*')).some(
            e => (e.innerText || '').trim() === '重新作答' && e.offsetParent !== null) || false;
        const byBox = el.closest('[class*="questionItem"], [class*="questionWrap"], [class*="answerView"], [class*="chioceView"], [class*="item_questionBox"]');
        out.byType[t] = out.byType[t] || {count: 0, doneBlocks: 0};
        out.byType[t].count += 1;
        if (done) out.byType[t].doneBlocks += 1;
    });
    out.text = (document.body.innerText || '').slice(0, 80).replace(/\s+/g, ' ');
    return out;
}"""

VIEWS = [
    ("u1/u1g15/u1g16", "U1 判断题(While you listen Task1)"),
    ("u1/u1g34/u1g35/u1g36/u1g37/u1g38", "U1 口语+陈述(Speaking out)"),
    ("u1/u1g48", "U1 Wrapping up"),
    ("u2/u2g65/u2g69/u2g70/u2g71", "U2 判断并改错(Task1)"),
    ("u2/u2g65/u2g69/u2g72/u2g73", "U2 单选题(Task2)"),
    ("u2/u2g65/u2g69/u2g74/u2g75", "U2 填空题(Task3)"),
    ("u2/u2g65/u2g76/u2g77", "U2 口语(After you listen)"),
    ("u3/u3g99/u3g100/u3g101", "U3 Task1"),
    ("u4/u4g145/u4g146", "U4 Task 区"),
    ("u12/u12g676/u12g677", "U12 量表/讨论"),
]


def main():
    pw, ctx, page = open_browser()
    player = next((p for p in ctx.pages if "_ipublishpc_default" in p.url), None)
    report = []
    for path, label in VIEWS:
        player.evaluate("(h) => { location.hash = h; }", f"#/{CID}/courseware/{path}")
        time.sleep(9)
        player.evaluate(
            "() => document.querySelectorAll('.ant-modal-wrap,.ant-modal,.ant-modal-mask,[class*=modal]').forEach(e=>e.style.display='none')")
        ipub = next((f for f in player.frames if "ipub.unipus.cn" in f.url), None)
        if ipub is None:
            print(f"{label}: (ipub 丢失)")
            report.append({"path": path, "label": label, "error": "no ipub"})
            continue
        try:
            r = ipub.evaluate(SCAN_JS)
            report.append({"path": path, "label": label, **r})
            types = ", ".join(f"{t}:{v['count']}题(完成块{v['doneBlocks']})" for t, v in r["byType"].items())
            print(f"{label}: {types}")
        except Exception as e:
            print(f"{label}: 读取失败 {str(e)[:50]}")
    with open("docs/manual_todo_report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    print("\n→ docs/manual_todo_report.json")
    release_browser(pw)


if __name__ == "__main__":
    main()
