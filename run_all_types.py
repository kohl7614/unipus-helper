#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""滚动真实容器渲染全部题目 → 逐题型处理未完成题(judge/choice/fill/evaluation/upload)。"""
import base64
import json
import random
import re
import time

from uc_browser import open_browser, release_browser
from uc_common import load_config, sleep_log
from uc_oral import ORAL_DIR, VOICES, tts_make, glm_speak_text
from uc_quiz import question_key, load_answers, save_answers

SCROLL_SEL = '[class*="pc_center-left"]'

SCAN_JS = r"""() => {
    const out = [];
    document.querySelectorAll('[class*="answer_questionBox"]').forEach((b, i) => {
        const qel = b.querySelector('[data-ipublish-question-type]');
        const ptype = qel ? qel.getAttribute('data-ipublish-question-type') : '?';
        const stemEl = b.querySelector('[class*="question-stem"]');
        const stem = (stemEl && stemEl.innerText || '').trim().slice(0, 300).replace(/\s+/g, ' ');
        const blk = b.closest('[class*="questionBlockNode"]');
        const done = blk ? Array.from(blk.querySelectorAll('*')).some(
            e => (e.innerText || '').trim() === '重新作答' && e.offsetParent !== null) : false;
        out.push({i, ptype, stem, done});
    });
    return out;
}"""

CLICK_OPT_JS = r"""(args) => {
    const box = document.querySelectorAll('[class*="answer_questionBox"]')[args.bi];
    if (!box) return {ok: false, err: 'no box'};
    if (!args.scroll) box.scrollIntoView({block: 'center'});
    const opts = Array.from(box.querySelectorAll('[class*="answer_option"]'))
        .filter(e => e.offsetParent !== null);
    const want = String(args.want).trim().toUpperCase();
    let target = opts.find(o => o.innerText.trim().toUpperCase() === want);
    if (!target && args.idx !== null && opts[args.idx]) target = opts[args.idx];
    if (!target) return {ok: false, err: 'no option: ' + want + ' have=' + opts.map(o => o.innerText.trim()).join(',')};
    target.click();
    return {ok: true, clicked: target.innerText.trim()};
}"""

TEXTAREA_JS = r"""(args) => {
    const box = document.querySelectorAll('[class*="answer_questionBox"]')[args.bi];
    if (!box) return false;
    if (!args.scroll) box.scrollIntoView({block: 'center'});
    const ta = box.querySelector('textarea');
    if (!ta) return false;
    const setter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set;
    setter.call(ta, args.v);
    ta.dispatchEvent(new Event('input', {bubbles: true}));
    return true;
}"""

SUBMIT_JS = r"""(args) => {
    const box = document.querySelectorAll('[class*="answer_questionBox"]')[args.bi];
    const scope = (box && box.closest('[class*="questionBlockNode"]')) || document;
    if (!args.scroll) { /* box 已滚动 */ }
    let target = null;
    scope.querySelectorAll('*').forEach(e => {
        const t = (e.innerText || '').trim();
        if (t === '提交' && e.offsetParent !== null) {
            if (!target || e.children.length < target.children.length) target = e;
        }
    });
    if (target) { target.click(); return true; }
    return false;
}"""

DONE_CHECK_JS = r"""(bi) => {
    const box = document.querySelectorAll('[class*="answer_questionBox"]')[bi];
    const blk = box && box.closest('[class*="questionBlockNode"]');
    return blk ? Array.from(blk.querySelectorAll('*')).some(
        e => (e.innerText || '').trim() === '重新作答' && e.offsetParent !== null) : false;
}"""


def main():
    cfg = load_config()
    dry = "--dry" in __import__("sys").argv
    pw, ctx, page = open_browser()
    player = next((p for p in ctx.pages if "_ipublishpc_default" in p.url), None)
    ipub = next((f for f in player.frames if "ipub.unipus.cn" in f.url), None)
    # 1. 滚动容器渲染全部题目
    print("[渲染] 滚动 pc_center-left 容器……")
    for i in range(40):
        ipub.evaluate(
            "(sel) => { const c = document.querySelector(sel); if (c) c.scrollBy(0, 2500); }", SCROLL_SEL)
        time.sleep(0.4)
    ipub.evaluate("(sel) => { const c = document.querySelector(sel); if (c) c.scrollTop = 0; }", SCROLL_SEL)
    time.sleep(1)
    boxes = ipub.evaluate(SCAN_JS)
    from collections import Counter
    c = Counter(b["ptype"] for b in boxes)
    print(f"[渲染完成] box {len(boxes)}: {json.dumps(dict(c), ensure_ascii=False)}")
    pending = [b for b in boxes if not b["done"]]
    print(f"[待处理] {len(pending)} 题")
    # 2. 逐题处理
    answers = load_answers()
    done_n = fail_n = 0
    for b in pending:
        bi, ptype, stem = b["i"], b["ptype"], b["stem"]
        print(f"---- box#{bi} [{ptype}] {stem[:55]} ----")
        k = question_key(stem)
        cached = answers.get(k)
        # 生成答案
        act = None
        if ptype in ("true_false",):
            act = (cached if cached and cached.get("kind") == "judge"
                   else None)
            if act is None:
                g = _glm_judge(stem, cfg)
                act = g
                if act:
                    answers[k] = {**act, "source": "glm"}
        elif ptype == "single_choice":
            act = None   # 选项从 DOM 交互时匹配
        elif ptype in ("fill_blanks", "fill_blanks_dropdown"):
            act = (cached if cached and cached.get("kind") == "text" else None)
            if act is None:
                g = _glm_fill(stem, cfg)
                act = g
                if act:
                    answers[k] = {**act, "source": "glm"}
        elif ptype == "evaluation":
            act = {"kind": "choice", "pick": 0}   # 量表:选第一项(正面)
        elif ptype == "multi_media_upload":
            act = {"kind": "upload"}
        if act:
            answers[k] = {**act, "source": act.get("source", "rule")} if k not in answers or \
                answers[k].get("kind") != act.get("kind") else answers[k]
            save_answers(answers)
        # 交互
        try:
            if ptype in ("true_false", "single_choice", "evaluation"):
                want = None
                idx = None
                if ptype == "true_false":
                    want = "T" if act.get("value") is True else "F"
                elif ptype == "single_choice":
                    idx = act.get("pick") if act else 0
                elif ptype == "evaluation":
                    idx = 0
                r = ipub.evaluate(CLICK_OPT_JS, {"bi": bi, "want": want, "idx": idx, "scroll": True})
                if not r.get("ok"):
                    print(f"  [选项!] {r.get('err', '')[:120]}")
                    fail_n += 1
                    continue
                print(f"  [选项✓] {r.get('clicked')}")
                time.sleep(random.uniform(2, 5))
                ok = ipub.evaluate(SUBMIT_JS, {"bi": bi, "scroll": True})
                time.sleep(2)
                graded = ipub.evaluate(DONE_CHECK_JS, bi)
                print(f"  [提交] {'✓' if ok else '(自动判题)'} 完成={graded}")
                done_n += 1 if (ok or graded) else 0
            elif ptype in ("fill_blanks", "fill_blanks_dropdown"):
                v = act.get("value", "") if act else ""
                ok = ipub.evaluate(TEXTAREA_JS, {"bi": bi, "v": v, "scroll": True})
                time.sleep(random.uniform(2, 4))
                sub = ipub.evaluate(SUBMIT_JS, {"bi": bi, "scroll": True})
                print(f"  [填空] 填入 {len(v)} 字符, 提交={'✓' if sub else '(自动)'}")
                done_n += 1
            elif ptype == "multi_media_upload":
                speak = cached.get("value") if cached and cached.get("kind") == "text" else \
                    glm_speak_text(stem, cfg)
                if not speak:
                    print("  [upload!] 无陈述文本")
                    fail_n += 1
                    continue
                mp3 = ORAL_DIR / f"upload_{question_key(stem)}.mp3"
                if not mp3.exists() and not tts_make(speak, mp3):
                    print("  [upload!] TTS 失败(重试 1 次)")
                    time.sleep(5)
                    if not tts_make(speak, mp3):
                        fail_n += 1
                        continue
                loc = ipub_frame_locator(ipub, bi)
                if loc:
                    loc.set_input_files(str(mp3))
                    time.sleep(random.uniform(4, 7))
                    sub = ipub.evaluate(SUBMIT_JS, {"bi": bi, "scroll": True})
                    print(f"  [upload] 音频已上传({mp3.stat().st_size//1024}KB), 提交={'✓' if sub else '?'}")
                    done_n += 1
                else:
                    fail_n += 1
            elif ptype == "oral_personal_state":
                print("  [oral] 网页录音不可行(见 progress.md)——跳过,留人工重录")
                continue
            time.sleep(random.uniform(30, 50))
        except Exception as e:
            print(f"  [!] {type(e).__name__}: {str(e)[:100]}")
            fail_n += 1
    print(f"\n[完成] 处理 {done_n} 题,失败 {fail_n}")


def ipub_frame_locator(ipub, bi):
    try:
        loc = ipub.locator('[class*="answer_questionBox"]').nth(bi).locator('input[type=file]')
        return loc
    except Exception:
        return None


def _glm_judge(stem, cfg):
    import ai_providers
    if not ai_providers.configured_providers(cfg):
        return None
    text, p = ai_providers.ask_llm(
        [{"role": "user", "content": f"判断题(基于听力材料):{stem}\n只输出 T 或 F。"}],
        cfg, max_tokens=10, temperature=0.1)
    if not text:
        return None
    t = text.strip().upper()
    v = True if t.startswith("T") else (False if t.startswith("F") else None)
    return {"kind": "judge", "value": v, "source": p} if v is not None else None


def _glm_fill(stem, cfg):
    import ai_providers
    if not ai_providers.configured_providers(cfg):
        return None
    text, p = ai_providers.ask_llm(
        [{"role": "user", "content": f"填空题(英语课程):{stem}\n只输出填空内容(简短)。"}],
        cfg, max_tokens=60, temperature=0.2)
    return {"kind": "text", "value": (text or "").strip(), "source": p} if text else None


if __name__ == "__main__":
    main()
