#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""当前视图(用户已导航到口语题)直接处理 8 道 oral_personal_state 题的真实录音提交。"""
import base64
import json
import random
import re
import time

from uc_browser import open_browser, release_browser
from uc_common import load_config, sleep_log
from uc_oral import (HOOK_JS, VOICES, ORAL_DIR, tts_make, glm_speak_text)

FEED_JS = r"""async (b64) => { return await window.__oralFeed(b64); }"""
import uc_quiz as Q

START_JS = r"""() => {
    const cands = Array.from(document.querySelectorAll('button,[role=button],[class*="oral-block-view-oral-text-record"],[class*="i-record"],[class*="oral-reply"] *'))
        .filter(e => e.offsetParent !== null);
    for (const e of cands) {
        const t = (e.innerText || '').replace(/\s+/g, '');
        if (/^(点击开始|开始录音|开始作答|开始|重新录音|重新作答)$/.test(t)) {
            e.scrollIntoView({block: 'center'});
            e.click(); return 'clicked:' + t;
        }
    }
    return 'not-found';
}"""

STATE_JS = r"""() => {
    const t = (document.body.innerText || '').replace(/\s+/g, ' ');
    return {recording: /录音中/.test(t) && !/重新录音/.test(t),
            done: /重新录音/.test(t), hint: t.slice(0, 100)};
}"""

STOP_JS = r"""() => {
    const cands = Array.from(document.querySelectorAll('button,[role=button],[class*="i-record"] *,[class*="oral-reply"] *'))
        .filter(e => e.offsetParent !== null);
    for (const e of cands) {
        const t = (e.innerText || '').replace(/\s+/g, '');
        if (/^(停止录音|完成录音|结束|停止)$/.test(t)) { e.click(); return 'clicked:' + t; }
    }
    return 'not-found';
}"""

SUBMIT_JS = r"""() => {
    let target = null;
    document.querySelectorAll('*').forEach(e => {
        const t = (e.innerText || '').trim();
        if (t === '提交' && e.offsetParent !== null) {
            if (!target || e.children.length < target.children.length) target = e;
        }
    });
    if (target) { target.click(); return true; }
    return false;
}"""

STEMS_JS = r"""() => {
    const out = [];
    document.querySelectorAll('[data-ipublish-question-type="oral_personal_state"]').forEach(el => {
        const comp = el.closest('[class*="oral-personal-state"]');
        if (comp) {
            const stem = (comp.querySelector('[class*="question-stem"]') || el.parentElement);
            out.push((stem.innerText || '').trim().slice(0, 400));
        }
    });
    return out;
}"""


def process_all(player, ipub, cfg, dry=False, limit=0):
    stems = ipub.evaluate(STEMS_JS)
    print(f"[oral] 视图内口语题 {len(stems)} 道(dry={dry})")
    results = []
    done = 0
    for i, stem in enumerate(stems):
        if limit and done >= limit:
            print(f"[limit] 已达上限 {limit}")
            break
        print(f"---- oral {i+1}/{len(stems)} [{stem[:45]}] ----")
        # GLM 陈述(缓存优先)
        answers = json.loads(open("docs/answers.json", encoding="utf-8").read())
        k = Q.question_key(stem)
        cached = answers.get(k)
        speak = cached.get("value") if cached and cached.get("kind") == "text" else None
        if not speak:
            speak = glm_speak_text(stem, cfg)
            if speak:
                answers[k] = {"kind": "text", "value": speak, "source": "glm",
                              "cached_at": time.strftime("%Y-%m-%d %H:%M:%S")}
                open("docs/answers.json", "w", encoding="utf-8").write(
                    json.dumps(answers, ensure_ascii=False, indent=1))
        if not speak:
            print("  [skip] GLM 未配置/失败")
            continue
        print(f"  [speak] {speak[:70]}...")
        if dry:
            print("  [dry-run] 不录音")
            results.append({"stem": stem[:40], "ok": True})
            continue
        # TTS
        ORAL_DIR.mkdir(exist_ok=True)
        mp3 = ORAL_DIR / f"oral_{i+1}.mp3"
        voice = random.choice(VOICES)
        if not mp3.exists() and not tts_make(speak, mp3, voice=voice):
            print("  [TTS!] 失败")
            continue
        print(f"  [TTS] {mp3.stat().st_size//1024}KB {voice}")
        # hook(幂等)
        st = ipub.evaluate(HOOK_JS)
        print(f"  [hook] {st}")
        # 滚动到该题的组件 + 点开始
        ipub.evaluate(
            """(i) => {
                const els = Array.from(document.querySelectorAll('[data-ipublish-question-type="oral_personal_state"]'));
                const el = els[i];
                const comp = el && el.closest('[class*="oral-personal-state"]');
                if (comp) comp.scrollIntoView({block: 'center'});
            }""", i)
        time.sleep(1.5)
        clicked = ipub.evaluate(START_JS)
        print(f"  [start] {clicked}")
        if "not-found" in clicked:
            continue
        time.sleep(6)   # 等准备倒计时(3s)+缓冲
        b64 = base64.b64encode(mp3.read_bytes()).decode()
        feed = ipub.evaluate(FEED_JS, b64)
        print(f"  [feed] {str(feed)[:50]}")
        # 等录音(音频时长或平台自动停),观察状态
        t0 = time.time()
        while time.time() - t0 < 90:
            time.sleep(5)
            stt = ipub.evaluate(STATE_JS)
            if stt.get("done"):
                print("  [状态] 已完成(重新录音出现)")
                break
            if time.time() - t0 > 60:
                stp = ipub.evaluate(STOP_JS)
                print(f"  [stop] {stp}")
                break
        time.sleep(3)
        # 提交
        ok = ipub.evaluate(SUBMIT_JS)
        print(f"  [submit] {'✓' if ok else '✗(可能已自动提交)'}")
        results.append({"stem": stem[:40], "ok": True, "submitted": bool(ok)})
        done += 1
        sleep_log(random.uniform(30, 50), "口语题间隔(防风控)")
    return results


def main():
    cfg = load_config()
    dry = "--dry" in sys.argv
    pw, ctx, page = open_browser()
    player = next((p for p in ctx.pages if "_ipublishpc_default" in p.url), None)
    ipub = next((f for f in player.frames if "ipub.unipus.cn" in f.url), None)
    r = process_all(player, ipub, cfg, dry=dry, limit=0)
    ok = sum(1 for x in r if x.get("ok"))
    print(f"\n[oral] 完成 {ok}/{len(r)}")
    release_browser(pw)


if __name__ == "__main__":
    import sys
    sys.exit(main())
