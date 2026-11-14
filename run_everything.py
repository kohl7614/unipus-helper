#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""最终全题型处理器:一次处理全部未完成题(single_choice/fill/dropdown/evaluation/upload)。

交互元素已逆向(2026-11-15):
  - 选项容器 chioceView_options / answer_option(自适应点击含字母前缀的最小子元素)
  - fill_blanks: input.answer_answerInput
  - fill_blanks_dropdown: 点「请选择」→ ant-select-dropdown
  - evaluation: ant-rate-star(星级,点第5颗=最积极)
  - upload: input[type=file](accept=图片;生成陈述文本图片上传)
  - oral_personal_state: 网页端录音不可行,跳过
"""
import base64
import json
import random
import re
import time

from uc_browser import open_browser, release_browser
from uc_common import load_config, sleep_log
from uc_oral import ORAL_DIR, tts_make, glm_speak_text
from uc_quiz import question_key, load_answers, save_answers

FIND_JS = r"""() => {
    const out = [];
    document.querySelectorAll('[data-ipublish-question-type]').forEach(el => {
        const t = el.getAttribute('data-ipublish-question-type');
        // 每题型的可交互容器
        const contMap = {
            'true_false': '[class*="view-parsing-answer_questionWrap"]',
            'single_choice': '[class*="chioceView_questionBox"]',
            'fill_blanks': '[class*="answerView_questionBox"]',
            'fill_blanks_dropdown': '[class*="answerView_questionBox"]',
            'evaluation': '[class*="item_questionBox"]',
            'multi_media_upload': '[class*="view-parsing-answer_wrapper"]',
        };
        const cont = el.closest(contMap[t] || '[class*="questionItem"]');
        if (!cont) return;
        const stemEl = cont.querySelector('[class*="question-stem"]');
        const blk = el.closest('[class*="questionBlockNode"]');
        const done = blk ? Array.from(blk.querySelectorAll('*')).some(
            e => (e.innerText || '').trim() === '重新作答' && e.offsetParent !== null) : false;
        out.push({type: t, stem: (stemEl && stemEl.innerText || el.parentElement.innerText || '')
                  .trim().slice(0, 300).replace(/\s+/g, ' '), done,
                  containerCls: (cont.className || '').toString().slice(0, 40)});
    });
    // 去重(同一容器可能命中多个)
    const seen = new Set();
    return out.filter(x => {
        const key = x.type + '|' + x.stem.slice(0, 50);
        if (seen.has(key)) return false;
        seen.add(key);
        return true;
    });
}"""

CLICK_SC_OPT_JS = r"""(args) => {
    const el = document.querySelector('[data-ipublish-question-type="single_choice"]');
    const cont = el.closest('[class*="chioceView_questionBox"]');
    const opts = Array.from(cont.querySelectorAll('*')).filter(e => {
        const t = (e.innerText || '').trim();
        return e.offsetParent !== null && new RegExp('^' + args.letter + '\\b').test(t) && t.length < 200 && t.length > 1;
    });
    if (!opts.length) return {ok: false, err: 'no opt ' + args.letter};
    opts[opts.length - 1].click();
    return {ok: true};
}"""

FILL_JS = r"""(args) => {
    const el = document.querySelector('[data-ipublish-question-type="' + args.ptype + '"]');
    const cont = el.closest('[class*="answerView_questionBox"]');
    const inp = cont.querySelector('input[class*="answer_answerInput"], input[type=text]');
    if (!inp) return false;
    const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
    setter.call(inp, args.v);
    inp.dispatchEvent(new Event('input', {bubbles: true}));
    return true;
}"""

DROPDOWN_JS = r"""(args) => {
    // 1. 点该题的「请选择」
    const el = document.querySelector('[data-ipublish-question-type="fill_blanks_dropdown"]');
    const cont = el.closest('[class*="answerView_questionBox"]');
    const sel = Array.from(cont.querySelectorAll('*')).filter(
        e => /请选择/.test((e.innerText || '')) && e.children.length <= 2 && e.offsetParent !== null);
    if (!sel.length) return {ok: false, err: 'no 请选择'};
    sel[0].click();
    return {ok: true};
}"""

DROPDOWN_PICK_JS = r"""(args) => {
    // 等 ant-select-dropdown 出现,点含目标文本的选项
    const dd = document.querySelector('[class*="ant-select-dropdown"]:not([class*="hidden"])');
    if (!dd) return {ok: false, err: 'no dropdown'};
    const items = Array.from(dd.querySelectorAll('*')).filter(
        e => (e.innerText || '').trim() === args.text && e.children.length === 0 && e.offsetParent !== null);
    if (!items.length) {
        const any = Array.from(dd.querySelectorAll('*')).filter(
            e => (e.innerText || '').includes(args.text) && e.offsetParent !== null && e.children.length <= 1);
        if (!any.length) return {ok: false, err: 'no item ' + args.text};
        any[0].click();
        return {ok: true, picked: any[0].innerText.trim().slice(0, 40)};
    }
    items[0].click();
    return {ok: true, picked: args.text};
}"""

RATE_JS = r"""(args) => {
    const el = document.querySelector('[data-ipublish-question-type="evaluation"]');
    const cont = el.closest('[class*="item_questionBox"]');
    const stars = Array.from(cont.querySelectorAll('[class*="ant-rate-star"]'))
        .filter(e => e.offsetParent !== null);
    if (!stars.length) return {ok: false, err: 'no stars'};
    stars[Math.min(args.n, stars.length) - 1].click();
    return {ok: true, stars: stars.length};
}"""

SUBMIT_JS = r"""(args) => {
    const el = document.querySelector('[data-ipublish-question-type="' + args.ptype + '"]');
    const blk = el.closest('[class*="questionBlockNode"]');
    const scope = blk || document;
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

DONE_JS = r"""(args) => {
    const el = document.querySelector('[data-ipublish-question-type="' + args.ptype + '"]');
    const blk = el.closest('[class*="questionBlockNode"]');
    return blk ? Array.from(blk.querySelectorAll('*')).some(
        e => (e.innerText || '').trim() === '重新作答' && e.offsetParent !== null) : false;
}"""

SCROLL_JS = r"""(el) => { if (el) el.scrollIntoView({block: 'center'}); }"""


def gen_image_from_text(text: str, out_png) -> bool:
    """陈述文本渲染成图片(upload 只收图片)。"""
    try:
        from PIL import Image, ImageDraw, ImageFont
        img = Image.new("RGB", (900, 500), "white")
        d = ImageDraw.Draw(img)
        try:
            font = ImageFont.truetype("arial.ttf", 22)
        except Exception:
            font = ImageFont.load_default()
        words = text.split()
        lines, cur = [], ""
        for w in words:
            if len(cur) + len(w) > 60:
                lines.append(cur)
                cur = w
            else:
                cur += " " + w
        lines.append(cur)
        y = 40
        for ln in lines[:12]:
            d.text((50, y), ln, fill="black", font=font)
            y += 38
        img.save(out_png)
        return True
    except Exception as e:
        print(f"    [img!] {str(e)[:60]}")
        return False


def main():
    cfg = load_config()
    dry = "--dry" in sys.argv
    pw, ctx, page = open_browser()
    player = next((p for p in ctx.pages if "_ipublishpc_default" in p.url), None)
    ipub = next((f for f in player.frames if "ipub.unipus.cn" in f.url), None)
    questions = ipub.evaluate(FIND_JS)
    from collections import Counter
    c = Counter(q["type"] for q in questions)
    pending = [q for q in questions if not q["done"]]
    pc = Counter(q["type"] for q in pending)
    print(f"全部 {len(questions)}: {json.dumps(dict(c), ensure_ascii=False)}")
    print(f"待处理 {len(pending)}: {json.dumps(dict(pc), ensure_ascii=False)}")
    answers = load_answers()
    stats = {}
    for q in pending:
        t, stem = q["type"], q["stem"]
        if t == "oral_personal_state":
            continue   # 人工重录
        if dry:
            print(f"  [dry {t}] {stem[:60]}")
            continue
        try:
            el_js = ('document.querySelector(\'[data-ipublish-question-type="'
                     + t + '"]\')')
            # 滚动到该题
            ipub.evaluate("(e) => { " + SCROLL_JS + " }",
                          ipub.evaluate("() => document.querySelector('[data-ipublish-question-type=\"" + t + "\"]')"))
            time.sleep(1)
            ok = False
            if t == "single_choice":
                # GLM 选项字母(选项文本在容器里,让 GLM 选)
                k = question_key(stem)
                cached = answers.get(k)
                letter = (cached or {}).get("letter")
                if not letter:
                    text, p = (None, None)
                    import ai_providers
                    if ai_providers.configured_providers(cfg):
                        text, p = ai_providers.ask_llm(
                            [{"role": "user", "content": f"单选题:{stem}\n只输出正确选项字母(A/B/C/D)。"}],
                            cfg, max_tokens=10, temperature=0.1)
                    letter = (text or "").strip().upper()[:1]
                    if letter and letter in "ABCD":
                        answers[k] = {"kind": "choice", "letter": letter, "source": p}
                        save_answers(answers)
                if not letter or letter not in "ABCD":
                    print(f"  [sc!] 无法判定选项")
                    continue
                r = ipub.evaluate(CLICK_SC_OPT_JS, {"letter": letter})
                ok = r.get("ok", False)
                print(f"  [choice] 选 {letter} → {'✓' if ok else r.get('err', '')[:60]}")
                if ok:
                    time.sleep(random.uniform(2, 4))
                    sub = ipub.evaluate(SUBMIT_JS, {"ptype": t})
                    time.sleep(2)
                    done = ipub.evaluate(DONE_JS, {"ptype": t})
                    print(f"    提交={'✓' if sub else '(自动)'} 完成={done}")
                    ok = ok and (sub or done)
            elif t == "fill_blanks":
                k = question_key(stem)
                act = answers.get(k)
                v = act.get("value") if act and act.get("kind") == "text" else None
                if not v:
                    import ai_providers
                    if ai_providers.configured_providers(cfg):
                        text, p = ai_providers.ask_llm(
                            [{"role": "user", "content": f"填空题:{stem}\n只输出空格处该填的内容(1-3个单词)。"}],
                            cfg, max_tokens=30, temperature=0.2)
                        v = (text or "").strip()
                        if v:
                            answers[k] = {"kind": "text", "value": v, "source": p}
                            save_answers(answers)
                if not v:
                    print(f"  [fill!] 无答案")
                    continue
                filled = ipub.evaluate(FILL_JS, {"ptype": t, "v": v})
                print(f"  [fill] 填入 '{v[:30]}' {'✓' if filled else '✗'}")
                if filled:
                    time.sleep(random.uniform(2, 4))
                    sub = ipub.evaluate(SUBMIT_JS, {"ptype": t})
                    time.sleep(2)
                    done = ipub.evaluate(DONE_JS, {"ptype": t})
                    print(f"    提交={'✓' if sub else '(自动)'} 完成={done}")
                    ok = sub or done
            elif t == "fill_blanks_dropdown":
                # GLM 给每空选词;交互:点请选择→dropdown→选项;每题多个空,循环处理第一个未填的
                dd1 = ipub.evaluate(DROPDOWN_JS, {})
                if not dd1.get("ok"):
                    print(f"  [dropdown] {dd1.get('err', '')[:50]}")
                    continue
                time.sleep(1.5)
                # 从 dropdown 里 GLM 选:先拿选项清单
                opts = ipub.evaluate(
                    "() => { const dd = document.querySelector('[class*=\"ant-select-dropdown\"]:not([class*=\"hidden\"])');"
                    " return dd ? Array.from(dd.querySelectorAll('[class*=\"ant-select-item\"]')).map(e => (e.innerText||'').trim()).filter(Boolean).slice(0, 12) : []; }")
                text, p = (None, None)
                import ai_providers
                if ai_providers.configured_providers(cfg):
                    text, p = ai_providers.ask_llm(
                        [{"role": "user", "content": f"填空选择(下拉选项):{stem}\n选项:{json.dumps(opts, ensure_ascii=False)}\n只输出最合适选项的原文。"}],
                        cfg, max_tokens=40, temperature=0.2)
                pick = (text or "").strip()
                r2 = ipub.evaluate(DROPDOWN_PICK_JS, {"text": pick})
                print(f"  [dropdown] 选 '{pick[:30]}' → {r2}")
                ok = r2.get("ok", False)
            elif t == "evaluation":
                r = ipub.evaluate(RATE_JS, {"n": 5})
                print(f"  [evaluation] 5星 → {r}")
                ok = r.get("ok", False)
            elif t == "multi_media_upload":
                k = question_key(stem)
                cached = answers.get(k)
                speak = cached.get("value") if cached and cached.get("kind") == "text" else \
                    glm_speak_text(stem, cfg)
                if not speak:
                    print(f"  [upload!] 无陈述文本")
                    continue
                ORAL_DIR.mkdir(exist_ok=True)
                png = ORAL_DIR / f"upload_{k}.png"
                if not png.exists() and not gen_image_from_text(speak, png):
                    continue
                try:
                    loc = ipub.locator('input[type=file][accept*="jpg"]').first
                    loc.set_input_files(str(png))
                    time.sleep(random.uniform(4, 7))
                    sub = ipub.evaluate(SUBMIT_JS, {"ptype": t})
                    time.sleep(2)
                    done = ipub.evaluate(DONE_JS, {"ptype": t})
                    print(f"  [upload] 图片上传✓ 提交={'✓' if sub else '?'} 完成={done}")
                    ok = True
                except Exception as e:
                    print(f"  [upload!] {str(e)[:80]}")
                    continue
            else:
                continue
            stats[t] = stats.get(t, 0) + (1 if ok else 0)
            sleep_log(random.uniform(30, 50), "提交间隔(防风控)")
        except Exception as e:
            print(f"  [!] {type(e).__name__}: {str(e)[:100]}")
    print(f"\n=== 各题型完成 ===\n{json.dumps(stats, ensure_ascii=False, indent=1)}")


if __name__ == "__main__":
    import sys
    main()
