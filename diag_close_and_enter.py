#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""循环关闭弹窗 → 输出播放器 DOM(目录树)。"""
import json

from uc_browser import open_browser, release_browser
from uc_common import RECON_DUMP


def main():
    pw, ctx, page = open_browser()
    player = next((p for p in ctx.pages if "_ipublishpc_default" in p.url), None)
    if player is None:
        print("[!] 无播放器页")
        release_browser(pw)
        return 1
    # 循环关弹窗(最多 8 轮)
    for i in range(8):
        closed = player.evaluate(
            """() => {
                const btns = Array.from(document.querySelectorAll('button'))
                    .filter(b => b.offsetParent !== null &&
                        /我知道了|知道了|确定|开始学习|继续学习/.test((b.innerText||'')));
                btns.forEach(b => b.click());
                return btns.map(b => b.innerText.trim());
            }"""
        )
        if not closed:
            print(f"[弹窗] 第 {i} 轮无弹窗,页面就绪。")
            break
        print(f"[弹窗] 第 {i} 轮关闭: {closed}")
        page.wait_for_timeout(2000)
    player.wait_for_timeout(3000)
    els = player.evaluate(
        """() => Array.from(document.querySelectorAll('a,button,li,div[class*=item],div[class*=node],div[class*=catalog],div[class*=chapter],div[class*=section],span[class*=title]'))
            .map(e => ({tag: e.tagName, txt: (e.innerText||'').slice(0,45).replace(/\\n/g,'|'),
                        cls: (e.className||'').toString().slice(0,50)}))
            .filter(e => e.txt && e.txt.length > 1).slice(0, 70)""")
    print(json.dumps(els, ensure_ascii=False, indent=1)[:4000])
    player.screenshot(path=str(RECON_DUMP / "player_after.png"))
    release_browser(pw)


if __name__ == "__main__":
    main()
