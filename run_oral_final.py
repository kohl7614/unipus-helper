#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""oral 最终方案:init script 预注入 → reload → 导航回口语视图 → 处理全部题。"""
import base64
import json
import random
import sys
import time

from uc_browser import open_browser, release_browser
from uc_common import load_config, sleep_log
from uc_oral import HOOK_JS_INIT, VOICES, ORAL_DIR, tts_make, glm_speak_text
from run_oral_now import (START_JS, STATE_JS, STOP_JS, SUBMIT_JS, STEMS_JS, process_all)

ORAL_VIEW_HASH = "#/course-v3:8d1e3b52700416e+cjyyzhstsjc+20260622/courseware/u1/u1g34/u1g35/u1g36/u1g37/u1g38"


def main():
    cfg = load_config()
    dry = "--dry" in sys.argv
    pw, ctx, page = open_browser()
    # 1. 页面加载前注入虚拟麦克风(全框架)
    ctx.add_init_script(HOOK_JS_INIT)
    print("[init] hook 预注入完成")
    player = next((p for p in ctx.pages if "_ipublishpc_default" in p.url), None)
    if player is None:
        print("[!] 无播放器页")
        release_browser(pw)
        return 1
    # 2. reload(组件 SDK 初始化时拿到 fake)
    try:
        player.reload(wait_until="domcontentloaded", timeout=60000)
    except Exception as e:
        print(f"[reload] {str(e)[:60]}")
    time.sleep(12)
    # 3. 导航回口语视图
    player.evaluate("(h) => { location.hash = h; }", ORAL_VIEW_HASH)
    time.sleep(12)
    player.evaluate(
        "() => document.querySelectorAll('.ant-modal-wrap,.ant-modal,.ant-modal-mask,[class*=modal]').forEach(e=>e.style.display='none')")
    ipub = next((f for f in player.frames if "ipub.unipus.cn" in f.url), None)
    if ipub is None:
        print("[!] ipub 未恢复")
        release_browser(pw)
        return 1
    # 4. 验证 hook 在 ipub frame 生效
    alive = ipub.evaluate("() => !!window.__oralMicInstalled")
    print(f"[验证] ipub hook: {alive}")
    if not alive:
        ipub.evaluate(HOOK_JS_INIT)
    # 5. 处理全部口语题
    from run_oral_now import process_all
    r = process_all(player, ipub, cfg, dry=dry, limit=0)
    ok = sum(1 for x in r if x.get("ok"))
    print(f"\n[oral] 处理 {ok}/{len(r)}")
    release_browser(pw)
    return 0


if __name__ == "__main__":
    sys.exit(main())
