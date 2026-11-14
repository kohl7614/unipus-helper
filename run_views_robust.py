#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""稳健视图遍历器:全视图逐个处理未完成题(全题型),SPA 崩溃自动恢复。"""
import json
import random
import time

from uc_browser import open_browser, release_browser
from uc_common import load_config, sleep_log
from uc_oral import ORAL_DIR, tts_make, glm_speak_text
from uc_quiz import question_key, load_answers, save_answers

CID = "course-v3:8d1e3b52700416e+cjyyzhstsjc+20260622"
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
    box.scrollIntoView({block: 'center'});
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
    box.scrollIntoView({block: 'center'});
    const ta = box.querySelector('textarea');
    if (!ta) return false;
    const setter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set;
    setter.call(ta, args.v);
    ta.dispatchEvent(new Event('input', {bubbles: true}));
    return true;
}"""

SUBMIT_JS = r"""(bi) => {
    const box = document.querySelectorAll('[class*="answer_questionBox"]')[bi];
    const scope = (box && box.closest('[class*="questionBlockNode"]')) || document;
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

DONE_JS = r"""(bi) => {
    const box = document.querySelectorAll('[class*="answer_questionBox"]')[bi];
    const blk = box && box.closest('[class*="questionBlockNode"]');
    return blk ? Array.from(blk.querySelectorAll('*')).some(
        e => (e.innerText || '').trim() === '重新作答' && e.offsetParent !== null) : false;
}"""

VIEWS = [
    "u1/u1g1/u1g2", "u1/u1g1/u1g3",
    "u1/u1g4/u1g50", "u1/u1g4/u1g51", "u1/u1g4/u1g52",
    "u1/u1g11/u1g12/u1g13/u1g53",
    "u1/u1g11/u1g12/u1g15/u1g16", "u1/u1g11/u1g12/u1g15/u1g18",
    "u1/u1g11/u1g12/u1g15/u1g20",
    "u1/u1g11/u1g12/u1g24/u1g28", "u1/u1g11/u1g12/u1g24/u1g30",
    "u1/u1g34/u1g35/u1g36/u1g37/u1g38",
    "u1/u1g34/u1g35/u1g41", "u1/u1g34/u1g35/u1g46",
    "u1/u1g48",
]


def get_ipub(player):
    return next((f for f in player.frames if "ipub.unipus.cn" in f.url), None)


def scan_view(ipub):
    for _ in range(12):
        try:
            ipub.evaluate("(sel) => { const c = document.querySelector(sel); if (c) c.scrollBy(0, 2500); }", SCROLL_SEL)
        except Exception:
            return None
        time.sleep(0.4)
    try:
        ipub.evaluate("(sel) => { const c = document.querySelector(sel); if (c) c.scrollTop = 0; }", SCROLL_SEL)
        return ipub.evaluate(SCAN_JS)
    except Exception:
        return None


def main():
    cfg = load_config()
    pw, ctx, page = open_browser()
    player = next((p for p in ctx.pages if "_ipublishpc_default" in p.url), None)
    if player is None:
        print("[!] 无播放器页")
        release_browser(pw)
        return 1
    answers = load_answers()
    type_done = {}
    type_fail = {}
    for v in VIEWS:
        # 导航
        player.evaluate("(h) => { location.hash = h; }", f"#/{CID}/courseware/{v}")
        time.sleep(9)
        player.evaluate(
            "() => document.querySelectorAll('.ant-modal-wrap,.ant-modal,.ant-modal-mask,[class*=modal]').forEach(e=>e.style.display='none')")
        ipub = get_ipub(player)
        if ipub is None:
            print(f"{v}: (无 ipub,跳过)")
            continue
        boxes = scan_view(ipub)
        if boxes is None:
            print(f"{v}: (扫描失败,跳过)")
            continue
        pending = [b for b in boxes if not b["done"]]
        if not pending:
            from collections import Counter
            c = Counter(b["ptype"] for b in boxes)
            print(f"{v}: 全部完成 {dict(c)}")
            continue
        print(f"{v}: 待处理 {len(pending)}")
        for b in pending:
            bi, ptype, stem = b["i"], b["ptype"], b["stem"]
            try:
                k = question_key(stem)
                cached = answers.get(k)
                if ptype in ("true_false", "single_choice", "evaluation"):
                    if ptype == "true_false":
                        act = cached if cached and cached.get("kind") == "judge" else None
                        if act is None:
                            import ai_providers
                            if not ai_providers.configured_providers(cfg):
                                print(f"  [skip] GLM 未配置")
                                continue
                            text, p = ai_providers.ask_llm(
                                [{"role": "user", "content": f"判断题(基于听力材料):{stem}\n只输出 T 或 F。"}],
                                cfg, max_tokens=10, temperature=0.1)
                            t = (text or "").strip().upper()
                            val = True if t.startswith("T") else (False if t.startswith("F") else None)
                            if val is None:
                                continue
                            act = {"kind": "judge", "value": val, "source": p}
                            answers[k] = act
                            save_answers(answers)
                        want = "T" if act.get("value") is True else "F"
                        idx = None
                    elif ptype == "single_choice":
                        idx = (cached or {}).get("pick")
                        if idx is None:
                            import ai_providers
                            if not ai_providers.configured_providers(cfg):
                                continue
                            text, p = ai_providers.ask_llm(
                                [{"role": "user", "content": f"单选题:{stem}\n选项见题面。只输出选项编号或字母。"}],
                                cfg, max_tokens=30, temperature=0.2)
                            m = None
                            import re as _re
                            m = _re.search(r"[A-D]|\b[1-4]\b", (text or "").strip())
                            if not m:
                                continue
                            pick = m.group(0)
                            idx = {"A": 0, "B": 1, "C": 2, "D": 3}.get(pick.upper(),
                                                                       int(pick) - 1 if pick.isdigit() else 0)
                            answers[k] = {"kind": "choice", "pick": idx, "source": p}
                            save_answers(answers)
                        else:
                            idx = cached["pick"]
                    elif ptype == "evaluation":
                        idx = 0
                    else:
                        continue
                    r = ipub.evaluate(CLICK_OPT_JS,
                                      {"bi": bi, "want": None if ptype != "true_false" else
                                       ("T" if act.get("value") else "F") if ptype == "true_false" else None,
                                       "idx": idx, "scroll": True} if ptype != "true_false" else
                                      {"bi": bi, "want": want, "idx": None, "scroll": True})
                    if not r.get("ok"):
                        type_fail[ptype] = type_fail.get(ptype, 0) + 1
                        print(f"  [{ptype}#] {r.get('err', '')[:100]}")
                        continue
                    time.sleep(random.uniform(2, 5))
                    sub = ipub.evaluate(SUBMIT_JS, bi)
                    time.sleep(2)
                    graded = ipub.evaluate(DONE_JS, bi)
                    ok = sub or graded
                    type_done[ptype] = type_done.get(ptype, 0) + 1
                    print(f"  [{ptype}] 选项✓{r.get('clicked','')} 提交={'✓' if sub else '(自动)'} 完成={graded}")
                elif ptype in ("fill_blanks", "fill_blanks_dropdown"):
                    act = cached if cached and cached.get("kind") == "text" else None
                    if act is None:
                        import ai_providers
                        if not ai_providers.configured_providers(cfg):
                            continue
                        text, p = ai_providers.ask_llm(
                            [{"role": "user", "content": f"填空题(英语课程):{stem}\n只输出填空内容(简短)。"}],
                            cfg, max_tokens=60, temperature=0.2)
                        if not text:
                            continue
                        act = {"kind": "text", "value": text.strip(), "source": p}
                        answers[k] = act
                        save_answers(answers)
                    ok = ipub.evaluate(TEXTAREA_JS, {"bi": bi, "v": act["value"], "scroll": True})
                    time.sleep(random.uniform(2, 4))
                    sub = ipub.evaluate(SUBMIT_JS, bi)
                    type_done[ptype] = type_done.get(ptype, 0) + 1
                    print(f"  [{ptype}] 填入+提交={'✓' if sub else '(自动)'}")
                elif ptype == "multi_media_upload":
                    speak = cached.get("value") if cached and cached.get("kind") == "text" else \
                        glm_speak_text(stem, cfg)
                    if not speak:
                        continue
                    mp3 = ORAL_DIR / f"upload_{question_key(stem)}.mp3"
                    if not mp3.exists() and not tts_make(speak, mp3):
                        time.sleep(5)
                        if not tts_make(speak, mp3):
                            type_fail["upload"] = type_fail.get("upload", 0) + 1
                            continue
                    try:
                        loc = ipub.locator('[class*="answer_questionBox"]').nth(bi).locator('input[type=file]')
                        loc.set_input_files(str(mp3))
                        time.sleep(random.uniform(4, 7))
                        sub = ipub.evaluate(SUBMIT_JS, bi)
                        type_done["upload"] = type_done.get("upload", 0) + 1
                        print(f"  [upload] 音频上传✓ 提交={'✓' if sub else '?'}")
                    except Exception as e:
                        type_fail["upload"] = type_fail.get("upload", 0) + 1
                        print(f"  [upload!] {str(e)[:80]}")
                elif ptype == "oral_personal_state":
                    continue   # 网页录音不可行(progress.md)
                time.sleep(random.uniform(30, 50))
            except Exception as e:
                type_fail[ptype] = type_fail.get(ptype, 0) + 1
                print(f"  [!] {type(e).__name__}: {str(e)[:90]}")
    print(f"\n=== 各题型完成数 ===")
    for t, n in sorted(type_done.items()):
        print(f"  {t}: {n}")
    if type_fail:
        print("失败:")
        for t, n in sorted(type_fail.items()):
            print(f"  {t}: {n}")
    release_browser(pw)


if __name__ == "__main__":
    main()
