#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""U校园自动化助手 · quiz(uai/ipublish 新体系,DOM 读题 + GLM 兜底)。

策略(design §3.7):
  1. 题目来源:导航到节点后从 ipub iframe DOM 读题(题干/选项/题型)
  2. 答案:缓存(answers.json) → GLM → 跳过记录
  3. **默认 dry-run**:题目+拟提交答案+依据 → docs/quiz_review.md,不发写请求
  4. --commit 才真实提交(填 textarea/点选项 → 点「提交」,间隔 30~50s 随机)
  5. --check-only:提交后读 answer/list 的 correctAnswers 回填缓存(学习模式)

题型(实测):judge(判断 T/F)、choice(单选/多选)、open(开放题 textarea)、group(复合)。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import time
from pathlib import Path

from uc_common import (DOCS, acquire_lock, ensure_dirs, load_answers,
                       load_config, load_state, progress_note, release_lock,
                       save_answers, save_state, sleep_log)
from uc_browser import open_browser, release_browser
from uc_study import build_leaves, CID, OPEN_ID

REVIEW_PATH = DOCS / "quiz_review.md"

QUESTION_JS = r"""() => {
    const out = {blocks: []};
    // 锚点:answer_questionBox(一题一个盒子,类名含随机 hash → 用属性包含)
    document.querySelectorAll('[class*="answer_questionBox"]').forEach((box, boxIdx) => {
        // 平台题型属性(最可靠):true_false / single_choice / multi_media_upload / ...
        const qel = box.querySelector('[data-ipublish-question-type]');
        const platformType = qel ? qel.getAttribute('data-ipublish-question-type') : '';
        const stemEl = box.querySelector('[class*="question-stem"], [class*="questionstem"]');
        const stem = (stemEl && stemEl.innerText || '').trim();
        const ta = box.querySelector('textarea');
        // 选项:answer_option(判断/选择通用)
        const opts = [];
        box.querySelectorAll('[class*="answer_option"]').forEach(o => {
            const t = (o.innerText || '').trim();
            if (t && t.length <= 60) opts.push({text: t.slice(0, 80)});
        });
        // 外层模式:含「提交」→ 需手动提交;纯「自动判题|计分」→ 选项点击即判分
        const blk = box.closest('[class*="questionBlockNode"]');
        const titleEl = blk && blk.querySelector('[class*="TitleView"]');
        const mode = (titleEl && titleEl.innerText || '').replace(/\s+/g, ' ').trim();
        const needSubmit = /提交/.test(mode);
        out.blocks.push({boxIdx, platformType, mode, needSubmit,
            questions: [{qi: boxIdx, stem: stem.slice(0, 600), hasTextarea: !!ta,
                         options: opts, boxIdx, platformType, needSubmit}]});
    });
    out.pageHint = (document.body.innerText || '').slice(0, 120).replace(/\s+/g, ' ');
    return out;
}"""


def question_key(stem: str) -> str:
    s = re.sub(r"\s+", "", stem or "")
    s = re.sub(r"[，。、,.:：?？!!'\"“”()（）]", "", s)
    return hashlib.md5(s.encode("utf-8")).hexdigest()[:16]


def glm_answer(q, cfg) -> dict | None:
    """GLM 兜底:判断/选择/开放题。"""
    try:
        import ai_providers
        if not ai_providers.configured_providers(cfg):
            return None
    except ImportError:
        return None
    qtype = q.get("type", "open")
    opts = "\n".join(f"{i}. {o['text']}" for i, o in enumerate(q.get("options", [])))
    hint = {
        "judge": "这是判断题(T/F 或 对/错)。只输出 T 或 F(或 对/错)。",
        "choice": "这是选择题。只输出正确选项的编号(如 2)或字母。",
        "open": "这是开放简答题。用英语写 3-5 句符合题意的回答(大学英语水平,口语化)。",
    }.get(qtype, "直接输出答案。")
    prompt = (f"你是大学英语课程做题助手。\n题型:{qtype}\n题干:{q['stem']}\n"
              f"选项:\n{opts}\n\n{hint}")
    text, provider = ai_providers.ask_llm([{"role": "user", "content": prompt}],
                                          cfg, max_tokens=400, temperature=0.2)
    if not text:
        return None
    text = text.strip()
    if qtype == "judge":
        v = bool(re.search(r"\bT\b|True|对|正确|Right", text, re.I)) and \
            not re.search(r"\bF\b|False|错", text, re.I)
        return {"kind": "judge", "value": v, "source": provider}
    if qtype == "choice":
        m = re.search(r"([0-9]+|[A-F])\b", text)
        return {"kind": "choice", "pick": m.group(1) if m else None, "source": provider}
    return {"kind": "text", "value": text[:800], "source": provider}


def classify(q) -> str:
    pt = (q.get("platformType") or "").lower()
    if "true_false" in pt:
        return "judge"
    if "choice" in pt and "single" in pt:
        return "choice"
    if "upload" in pt or "media" in pt:
        return "upload"
    if q.get("hasTextarea"):
        return "open"
    if "自动判题" in (q.get("mode") or "") and not q.get("hasTextarea"):
        return "judge"
    return "unknown"


def read_questions(player) -> list:
    """在 ipub iframe 里读题。"""
    for f in player.frames:
        if "ipub.unipus.cn" not in f.url:
            continue
        try:
            data = f.evaluate(QUESTION_JS)
        except Exception:
            continue
        if data.get("blocks"):
            out = []
            for blk in data["blocks"]:
                for q in blk.get("questions", []):
                    q["mode"] = blk.get("mode", "")
                    q["type"] = classify(q)
                    out.append(q)
            return out
    return []


def write_review(entries: list, dry: bool) -> Path:
    ensure_dirs()
    lines = ["# U校园 quiz 做题审查", "",
             f"> 生成于 {time.strftime('%Y-%m-%d %H:%M:%S')};模式: {'DRY-RUN(未提交)' if dry else 'COMMIT(已提交)'}", ""]
    for e in entries:
        lines.append(f"## 节点 {e['key']} ({e['name']})")
        for i, q in enumerate(e["questions"]):
            lines.append(f"### Q{i+1} [{q.get('type')}] 模式:{q.get('mode')}")
            lines.append(f"**题干**: {q.get('stem', '')[:400]}")
            for o in q.get("options", []):
                lines.append(f"- {o['text']}")
            ans = q.get("final_answer") or {}
            lines.append(f"**拟提交**: {json.dumps(ans, ensure_ascii=False)[:300]}")
            lines.append(f"**依据**: {q.get('basis', '')}")
            lines.append("")
    REVIEW_PATH.write_text("\n".join(lines), encoding="utf-8")
    return REVIEW_PATH


def commit_answer(player, ipub_frame, q, ans) -> bool:
    """真实提交单题(boxIndex 定位:点 answer_option → 点 block 级提交)。"""
    try:
        bi = q.get("boxIdx", 0)
        kind = ans.get("kind")
        if kind in ("judge", "choice"):
            # 判断:T/F;选择:按文本匹配 answer_option
            want = "T" if ans.get("value") is True or str(ans.get("value")).upper() == "T" else \
                   "F" if ans.get("value") is False or str(ans.get("value")).upper() == "F" else \
                   str(ans.get("pick") or ans.get("value") or "")
            clicked = ipub_frame.evaluate(
                """(args) => {
                    const box = document.querySelectorAll('[class*="answer_questionBox"]')[args.bi];
                    if (!box) return {ok: false, err: 'no box ' + args.bi};
                    const opts = Array.from(box.querySelectorAll('[class*="answer_option"]'))
                        .filter(e => e.offsetParent !== null);
                    const want = String(args.want).trim().toUpperCase();
                    let target = opts.find(o => o.innerText.trim().toUpperCase() === want);
                    if (!target && args.idx !== null && opts[args.idx]) target = opts[args.idx];
                    if (!target) return {ok: false, err: 'option not found: ' + want +
                        ' opts=' + opts.map(o => o.innerText.trim()).join(',')};
                    target.click();
                    return {ok: true, clicked: target.innerText.trim()};
                }""",
                {"bi": bi, "want": want,
                 "idx": ans.get("pick") if isinstance(ans.get("pick"), int) else None})
            if not clicked.get("ok"):
                print(f"  [commit!] 选项点击失败: {clicked.get('err', '')[:120]}")
                return False
            print(f"  [commit] 已点选项 {clicked.get('clicked')}")
            time.sleep(random.uniform(2, 5))
        elif kind == "text":
            filled = ipub_frame.evaluate(
                """(args) => {
                    const box = document.querySelectorAll('[class*="answer_questionBox"]')[args.bi];
                    if (!box) return false;
                    const ta = box.querySelector('textarea');
                    if (!ta) return false;
                    const setter = Object.getOwnPropertyDescriptor(
                        window.HTMLTextAreaElement.prototype, 'value').set;
                    setter.call(ta, args.v);
                    ta.dispatchEvent(new Event('input', {bubbles: true}));
                    return true;
                }""",
                {"bi": bi, "v": ans.get("value", "")})
            if not filled:
                print("  [commit!] textarea 未找到")
                return False
            time.sleep(random.uniform(2, 5))
        else:
            return False
        # 点提交:block 内含「提交」文本的可见最小元素(i-button 是 span 非标准 button)
        ok = ipub_frame.evaluate(
            """(bi) => {
                const box = document.querySelectorAll('[class*="answer_questionBox"]')[bi];
                const scope = (box && box.closest('[class*="questionBlockNode"]')) || document;
                let target = null;
                scope.querySelectorAll('*').forEach(e => {
                    const t = (e.innerText || '').trim();
                    if (t !== '提交' || e.offsetParent === null) return;
                    if (!target || e.children.length < target.children.length) target = e;
                });
                if (target) { target.click(); return true; }
                return false;
            }""", bi)
        return bool(ok)
    except Exception as e:
        print(f"  [commit!] {str(e)[:100]}")
        return False


def commit_upload(player, ipub_frame, q, cfg) -> bool:
    """upload 题自动作答:生成 TTS 音频(陈述答案语音)→ ant-upload input[type=file] 上传。"""
    try:
        stem = q.get("stem", "")
        import uc_oral as O
        import uc_quiz as Q
        answers = load_answers()
        k = question_key(stem)
        cached = answers.get(k)
        speak = cached.get("value") if cached and cached.get("kind") == "text" else None
        if not speak:
            speak = O.glm_speak_text(stem, cfg)
            if speak:
                answers[k] = {"kind": "text", "value": speak, "source": "glm",
                              "cached_at": time.strftime("%Y-%m-%d %H:%M:%S")}
                save_answers(answers)
        if not speak:
            print("  [upload!] 无答案文本,跳过")
            return False
        mp3 = O.ORAL_DIR / f"upload_{question_key(stem)}.mp3"
        O.ORAL_DIR.mkdir(exist_ok=True)
        if not mp3.exists() and not O.tts_make(speak, mp3):
            print("  [upload!] TTS 失败")
            return False
        # 定位该 box 的 file input(Playwright set_input_files)
        bi = q.get("boxIdx", 0)
        input_el = ipub_frame.evaluate(
            """(bi) => {
                const box = document.querySelectorAll('[class*="answer_questionBox"]')[bi];
                if (!box) return null;
                const inp = box.querySelector('input[type=file]');
                return inp ? {found: true} : {found: false};
            }""", bi)
        if not (input_el or {}).get("found"):
            print("  [upload!] 无 file input")
            return False
        # set_input_files 需要元素句柄:用 frame locator
        loc = ipub_frame.locator('[class*="answer_questionBox"]').nth(bi).locator('input[type=file]')
        loc.set_input_files(str(mp3))
        time.sleep(random.uniform(3, 6))
        # 提交
        ok = ipub_frame.evaluate(
            """(bi) => {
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
            }""", bi)
        return bool(ok)
    except Exception as e:
        print(f"  [upload!] {str(e)[:120]}")
        return False


def cmd_quiz(args):
    global CID, OPEN_ID
    cfg = load_config()
    CID = cfg["course_id"]
    OPEN_ID = cfg["open_id"]
    st = load_state()
    dry = not args.commit
    if not acquire_lock():
        print("[quiz!] 已有会话进程持锁。")
        return 1
    try:
        pw, ctx, page = open_browser()
        player = next((p for p in ctx.pages if "_ipublishpc_default" in p.url), None)
        if player is None:
            print("[quiz!] 无播放器页(先打开课程「开始学习」)。")
            release_browser(pw)
            return 1
        try:
            tok = json.loads(open("docs/tokens_live.json", encoding="utf-8").read())
        except FileNotFoundError:
            print("[quiz!] 无 docs/tokens_live.json(先跑 diag_steal_token.py)")
            release_browser(pw)
            return 1
        answers = load_answers()
        units = build_leaves()
        entries, submitted = [], 0
        # 找有题目的叶子:优先 Leaf 层带 Task/练习名称的
        pace = cfg["pace"]
        for u in units:
            if args.unit and u["unit"] != f"u{args.unit}":
                continue
            for lf in u["leaves"]:
                if not re.search(r"task|listen|view|discuss|present|exercise|quiz",
                                 lf["name"], re.I) and not args.all:
                    continue
                print(f"---- 探测 {lf['leaf']} [{lf['name'][:40]}] ----")
                # 导航
                hash_ = f"#/{CID}/courseware/{lf['path']}"
                player.evaluate("(h) => { location.hash = h; }", hash_)
                time.sleep(8)
                player.evaluate(
                    "() => document.querySelectorAll('.ant-modal-wrap,.ant-modal,.ant-modal-mask,"
                    "[class*=modal]').forEach(e=>e.style.display='none')")
                time.sleep(2)
                ipub = next((f for f in player.frames if "ipub.unipus.cn" in f.url), None)
                if ipub is None:
                    continue
                qs = read_questions(player)
                if not qs:
                    continue
                print(f"  题目 {len(qs)} 道(类型: {set(q['type'] for q in qs)})")
                for q in qs:
                    stem = q.get("stem", "")
                    k = question_key(stem)
                    cached = answers.get(k)
                    if cached:
                        q["final_answer"], q["basis"] = cached, f"缓存({cached.get('source','?')})"
                    else:
                        g = glm_answer(q, cfg)
                        if g:
                            q["final_answer"], q["basis"] = g, f"GLM({g.get('source')})"
                            answers[k] = {**g, "cached_at": time.strftime("%Y-%m-%d %H:%M:%S")}
                        else:
                            q["final_answer"], q["basis"] = {"kind": "skip"}, "GLM 未配置/失败"
                    save_answers(answers)
                entries.append({"key": f"{u['unit']}/{lf['leaf']}", "name": lf["name"],
                                "questions": qs})
                if not dry:
                    ipub = next((f for f in player.frames if "ipub.unipus.cn" in f.url), None)
                    for q in qs:
                        if args.limit and submitted >= args.limit:
                            print(f"  [limit] 已达本次提交上限 {args.limit},跳过后续作答/提交。")
                            break
                        if q.get("final_answer", {}).get("kind") == "skip":
                            continue
                        if q.get("type") == "upload":
                            ok_up = commit_upload(player, ipub, q, cfg)
                            if ok_up:
                                submitted += 1
                                print(f"  [commit] upload 已上传(累计 {submitted})")
                                sleep_log(random.uniform(pace["submit_min"], pace["submit_max"]), "提交间隔")
                            continue
                        ok = commit_answer(player, ipub, q, q["final_answer"])
                        if ok:
                            submitted += 1
                            print(f"  [commit] 已提交 1 题(累计 {submitted})")
                            sleep_log(random.uniform(pace["submit_min"], pace["submit_max"]), "提交间隔")
                else:
                    print(f"  [dry-run] {len(qs)} 题已记录,不提交")
                if args.max_nodes and len(entries) >= args.max_nodes:
                    break
            if args.max_nodes and len(entries) >= args.max_nodes:
                break
        out = write_review(entries, dry)
        st["quiz_last"] = {"entries": len(entries), "submitted": submitted,
                           "mode": "commit" if not dry else "dry-run"}
        save_state(st)
        progress_note(f"quiz: {len(entries)} 节点 {sum(len(e['questions']) for e in entries)} 题,"
                      f"模式={'commit' if not dry else 'dry-run'},提交 {submitted}。")
        print(f"[ok] review → {out}")
        release_browser(pw)
        return 0
    finally:
        release_lock()


def main(argv=None):
    ensure_dirs()
    ap = argparse.ArgumentParser(description="uc quiz")
    ap.add_argument("--unit", type=int, default=0, help="只跑第 N 单元")
    ap.add_argument("--dry-run", action="store_true", default=True)
    ap.add_argument("--commit", action="store_true", help="真实提交(默认 dry-run)")
    ap.add_argument("--all", action="store_true", help="探测全部叶子(默认只探测 Task/练习类)")
    ap.add_argument("--max-nodes", type=int, default=0)
    ap.add_argument("--limit", type=int, default=0, help="commit 模式下最多提交题数(0=不限)")
    a = ap.parse_args(argv)
    return cmd_quiz(a)


if __name__ == "__main__":
    main()
