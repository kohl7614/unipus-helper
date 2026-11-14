#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""播放器页 DOM 结构分析:目录树/节列表元素。"""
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
    player.screenshot(path=str(RECON_DUMP / "player_now.png"))
    els = player.evaluate(
        """() => Array.from(document.querySelectorAll('a,button,li,[class*=item],[class*=node],[class*=catalog],[class*=menu],[class*=chapter],[class*=section],[class*=tree]'))
            .map(e => ({tag: e.tagName, txt: (e.innerText||'').slice(0,40).replace(/\\n/g,'|'),
                        cls: (e.className||'').toString().slice(0,55),
                        id: e.id||''}))
            .filter(e => e.txt && e.txt.length > 1).slice(0, 60)""")
    print(json.dumps(els, ensure_ascii=False, indent=1)[:3500])
    release_browser(pw)


if __name__ == "__main__":
    main()
