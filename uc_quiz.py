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
    document.querySelectorAll('[class*="answer_questionBox"]').forEach((box, qi) => {
        // 题干:question-stem(questionTitle 的本体,排除 TitleView 标题条)
        const stemEl = box.querySelector('[class*="question-stem"], [class*="questionstem"]');
        const stem = (stemEl && stemEl.innerText || '').trim();
        if (!stem) return;
        const ta = box.querySelector('textarea');
        // 选项:label/radio 类元素
        const opts = [];
        box.querySelectorAll('label, [class*="choice-item"], [class*="option-item"]').forEach(o => {
            const t = (o.innerText || '').trim();
            if (t && t.length <= 60) opts.push({text: t.slice(0, 80)});
        });
        const radios = [];
        box.querySelectorAll('input[type=radio],input[type=checkbox]').forEach(inp => {
            radios.push({name: inp.name || '', value: (inp.value || '').slice(0, 40), checked: inp.checked});
        });
        // 外层模式(提交/自动判题|计分):从最近的 block 标题拿
        const blk = box.closest('[class*="questionBlockNode"]');
        const titleEl = blk && blk.querySelector('[class*="TitleView"]');
        const mode = (titleEl && titleEl.innerText || '').replace(/\s+/g, ' ').trim();
        out.blocks.push({index: qi, mode,
            questions: [{qi, stem: stem.slice(0, 600), hasTextarea: !!ta, options: opts, radios}]});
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
    if q.get("radios"):
        return "judge" if any(r["value"].upper() in ("T", "F") for r in q["radios"]) else "choice"
    if q.get("options"):
        texts = [o["text"].strip().upper() for o in q["options"]]
        if texts and all(t in ("T", "F", "TRUE", "FALSE", "对", "错", "正确", "错误") for t in texts):
            return "judge"
        return "choice"
    if q.get("hasTextarea"):
        return "open"
    # 启发:自动判题模式 + 无 textarea → 判断/选择(选项组件未渲染为 label)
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
    """真实提交单题(填 textarea 或点选项 → 点提交)。"""
    try:
        if ans.get("kind") == "text" and q.get("hasTextarea"):
            ipub_frame.evaluate(
                """(v) => {
                    const ta = document.querySelector('.i-question_i-question-container textarea, textarea');
                    if (!ta) return false;
                    const setter = Object.getOwnPropertyDescriptor(
                        window.HTMLTextAreaElement.prototype, 'value').set;
                    setter.call(ta, v);
                    ta.dispatchEvent(new Event('input', {bubbles: true}));
                    return true;
                }""", ans.get("value", ""))
        elif ans.get("kind") in ("judge", "choice") and q.get("options"):
            want = str(ans.get("value")) if ans["kind"] == "judge" else str(ans.get("pick"))
            idx = None
            for i, o in enumerate(q["options"]):
                ot = o["text"].strip().upper()
                if ot == want.upper() or ot in ("T",) and want.upper() == "TRUE" or \
                        (ot == "F" and want.upper() in ("FALSE",)):
                    idx = i
            if idx is None and ans["kind"] == "choice" and ans.get("pick"):
                try:
                    idx = int(ans["pick"])
                except ValueError:
                    idx = {"A": 0, "B": 1, "C": 2, "D": 3}.get(ans["pick"].upper())
            if idx is None:
                return False
            ipub_frame.evaluate(
                """(i) => {
                    const q = document.querySelector('.i-question_i-question-container, [class*=i-question-container]');
                    const labels = q.querySelectorAll('label, [class*=choice-item], [class*=choice] label');
                    if (labels[i]) labels[i].click();
                    return labels.length;
                }""", idx)
        time.sleep(random.uniform(2, 5))
        # 点提交
        ok = ipub_frame.evaluate(
            """() => {
                const btns = Array.from(document.querySelectorAll('button'))
                    .filter(b => b.offsetParent !== null && (b.innerText || '').trim() === '提交');
                if (btns.length) { btns[0].click(); return true; }
                return false;
            }""")
        return bool(ok)
    except Exception as e:
        print(f"  [commit!] {str(e)[:100]}")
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
                        if q.get("final_answer", {}).get("kind") == "skip":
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
    a = ap.parse_args(argv)
    return cmd_quiz(a)


if __name__ == "__main__":
    main()
