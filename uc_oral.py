#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""U校园自动化助手 · oral:口语/录音题自动作答(新 ipublish 体系)。

题型:oral_personal_state(个人陈述,准备 3s + 作答时长上限 + MediaRecorder 录音)。
方案:
  1. GLM 生成陈述文本 → edge-tts 转语音(neural 音色,-15% 语速≈120wpm)
  2. hook getUserMedia(虚拟麦克风):返回 AudioContext MediaStreamDestination,
     TTS 音频 decode 后喂入 → 页面 MediaRecorder 录到的即答案语音
  3. 点击「点击开始」→ 等准备倒计时 → 音频播放中录音 → 音频结束自动/手动停止
  4. dry-run 只生成文本与音频;--commit 才真实录音提交
"""
from __future__ import annotations

import argparse
import base64
import json
import random
import re
import subprocess
import sys
import time
from pathlib import Path

from uc_common import BASE, DOCS, acquire_lock, load_config, load_state, progress_note, release_lock, save_state, sleep_log
from uc_browser import open_browser, release_browser
from uc_study import build_leaves, CID, OPEN_ID

ORAL_DIR = BASE / "media_oral"
VOICES = ["en-US-AvaNeural", "en-US-GuyNeural", "en-US-JennyNeural"]

HOOK_JS = r"""() => {
    if (window.__oralMicInstalled) return 'already';
    const fake = async (constraints) => {
        window.__oralAudioCtx = window.__oralAudioCtx || new AudioContext();
        const ctx = window.__oralAudioCtx;
        window.__oralDest = window.__oralDest || ctx.createMediaStreamDestination();
        const silent = ctx.createOscillator();
        const g = ctx.createGain();
        g.gain.value = 0.0001;
        silent.connect(g); g.connect(window.__oralDest);
        try { silent.start(); } catch (e) {}
        return window.__oralDest.stream;
    };
    if (navigator.mediaDevices && navigator.mediaDevices.getUserMedia) {
        navigator.mediaDevices.getUserMedia = fake;
    }
    if (navigator.mediaDevices && navigator.mediaDevices.getDisplayMedia) {
        // 保持原样:屏幕共享不影响
    }
    const legacy = navigator.getUserMedia || navigator.webkitGetUserMedia ||
                   navigator.mozGetUserMedia || navigator.msGetUserMedia;
    if (legacy) {
        navigator.getUserMedia = navigator.webkitGetUserMedia = function(c, ok, fail) {
            fake(c).then(ok, fail);
        };
    }
    window.__oralFeed = async (b64) => {
        const ctx = window.__oralAudioCtx;
        if (!ctx) return 'no ctx';
        const raw = Uint8Array.from(atob(b64), c => c.charCodeAt(0));
        const buf = await ctx.decodeAudioData(raw.buffer);
        if (window.__oralSrc) { try { window.__oralSrc.stop(); } catch (e) {} }
        const src = ctx.createBufferSource();
        src.buffer = buf;
        src.connect(window.__oralDest);
        src.start();
        window.__oralSrc = src;
        return 'feeding ' + Math.round(buf.duration) + 's';
    };
    window.__oralStopFeed = () => { try { window.__oralSrc && window.__oralSrc.stop(); } catch (e) {} };
    window.__oralMicInstalled = true;
    return 'installed';
}"""


HOOK_JS_INIT = ("try { (" + HOOK_JS.rstrip() + ")(); } catch (e) "
                "{ window.__oralHookErr = String(e); }")

START_JS = r"""() => {
    // 找「点击开始」/开始录音按钮
    const cands = Array.from(document.querySelectorAll('button,[role=button],[class*="oral-block-view-oral-text-record"],[class*="i-record"],[class*="oral-reply"] *'))
        .filter(e => e.offsetParent !== null);
    for (const e of cands) {
        const t = (e.innerText || '').replace(/\s+/g, '');
        if (/^(点击开始|开始录音|开始作答|开始|重新录音|重新作答)$/.test(t)) {
            e.click(); return 'clicked:' + t;
        }
    }
    return 'not-found';
}"""

STATE_JS = r"""() => {
    const t = (document.body.innerText || '').replace(/\s+/g, ' ');
    return {
        recording: /录音中|正在录音|重新录音/.test(t),
        countdown: /准备时长/.test(t),
        done: /重新录音|已提交|上传成功/.test(t),
        hint: t.slice(0, 150),
    };
}"""

STOP_JS = r"""() => {
    const cands = Array.from(document.querySelectorAll('button,[role=button],div[class*=record-stop],[class*=i-record] *'))
        .filter(e => e.offsetParent !== null);
    for (const e of cands) {
        const t = (e.innerText || '').replace(/\s+/g, '');
        if (/^(停止录音|完成录音|结束|停止|重新录音)$/.test(t)) {
            e.click(); return 'clicked:' + t;
        }
    }
    return 'not-found';
}"""

SUBMIT_JS = r"""() => {
    const scope = document;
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


def tts_make(text: str, out_mp3: Path, voice: str = "en-US-AvaNeural", rate: str = "-15%") -> bool:
    """edge-tts 子进程生成语音(playwright 占主线程事件循环,必须子进程)。"""
    cmd = [sys.executable, "-m", "edge_tts", "--voice", voice, f"--rate={rate}",
           f"--text={text}", f"--write-media={out_mp3}"]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=90)
        return out_mp3.exists() and out_mp3.stat().st_size > 1000
    except Exception as e:
        print(f"  [tts!] {str(e)[:80]}")
        return False


def glm_speak_text(stem: str, cfg) -> str | None:
    """GLM 生成口语陈述文本(30-60 秒口播量)。"""
    import ai_providers
    if not ai_providers.configured_providers(cfg):
        return None
    prompt = (f"你是大学英语课程的学生。口语陈述题:\n{stem}\n\n"
              "请用英语写一段 80-120 词的口语化陈述(第一人称,自然流畅,像随口说出来的,不要书面腔,不要列表)。"
              "只输出陈述内容本身。")
    text, provider = ai_providers.ask_llm([{"role": "user", "content": prompt}],
                                          cfg, max_tokens=400, temperature=0.6)
    return (text or "").strip() or None


def answer_oral_block(player, ipub, box_idx, stem, cfg, dry=True) -> dict:
    """自动作答一个 oral_personal_state 题(boxIndex 定位)。"""
    result = {"stem": stem[:80], "steps": []}
    # 1. GLM 陈述文本(优先缓存)
    import uc_quiz as Q
    answers = json.loads(open(DOCS / "answers.json", encoding="utf-8").read()) \
        if (DOCS / "answers.json").exists() else {}
    k = Q.question_key(stem)
    cached = answers.get(k)
    if cached and cached.get("kind") == "text":
        speak = cached.get("value")
        result["steps"].append("答案来自缓存")
    else:
        speak = glm_speak_text(stem, cfg)
        if speak:
            answers[k] = {"kind": "text", "value": speak, "source": "glm",
                          "cached_at": time.strftime("%Y-%m-%d %H:%M:%S")}
            Q.save_answers(answers)
            result["steps"].append("GLM 生成陈述")
    if not speak:
        result["steps"].append("GLM 未配置/失败 → 跳过")
        result["ok"] = False
        return result
    result["speak"] = speak[:120]
    if dry:
        result["steps"].append("dry-run:不录音")
        result["ok"] = True
        return result
    # 2. TTS 生成音频
    ORAL_DIR.mkdir(exist_ok=True)
    voice = random.choice(VOICES)
    mp3 = ORAL_DIR / f"{re.sub(r'[^a-zA-Z0-9]', '', stem[:20]) or 'oral'}.mp3"
    if not tts_make(speak, mp3, voice=voice):
        result["steps"].append("TTS 失败")
        result["ok"] = False
        return result
    result["steps"].append(f"TTS ok({mp3.stat().st_size // 1024}KB,{voice})")
    # 3. 安装虚拟麦克风 hook
    state = ipub.evaluate(HOOK_JS)
    result["steps"].append(f"hook:{state}")
    # 4. 点开始
    clicked = ipub.evaluate(START_JS)
    result["steps"].append(f"start:{clicked}")
    if "not-found" in clicked:
        result["ok"] = False
        return result
    # 5. 等准备倒计时(≤6s)后喂音频
    time.sleep(6)
    b64 = base64.b64encode(mp3.read_bytes()).decode()
    feed = ipub.evaluate(FEED_JS, b64)
    result["steps"].append(f"feed:{str(feed)[:40]}")
    # 6. 等录音进行(音频时长+缓冲),期间观察状态
    est = 30
    t0 = time.time()
    while time.time() - t0 < est:
        time.sleep(5)
        st = ipub.evaluate(STATE_JS)
        if st.get("done"):
            break
    # 7. 停止录音(若仍在录)
    st = ipub.evaluate(STATE_JS)
    if st.get("recording"):
        ipub.evaluate(STOP_JS)
        time.sleep(3)
    result["steps"].append("stop/submit")
    # 8. 提交
    ok = ipub.evaluate(SUBMIT_JS)
    result["steps"].append(f"submit:{'ok' if ok else 'not-found'}")
    result["ok"] = True
    return result


def cmd_oral(args):
    global CID, OPEN_ID
    cfg = load_config()
    CID = cfg["course_id"]
    OPEN_ID = cfg["open_id"]
    if not acquire_lock():
        print("[oral!] 已有会话持锁。")
        return 1
    try:
        pw, ctx, page = open_browser()
        # 虚拟麦克风 hook 必须在页面 JS 之前注入(add_init_script,幂等)——
        # 录音 SDK 在页面加载时缓存 getUserMedia 引用,后装无效(实测教训)
        ctx.add_init_script(HOOK_JS_INIT)
        player = next((p for p in ctx.pages if "_ipublishpc_default" in p.url), None)
        if player is None:
            print("[oral!] 无播放器页")
            release_browser(pw)
            return 1
        dry = not args.commit
        if dry is False:
            # commit 模式:reload 让 init script 生效(全框架,含 ipub iframe)
            print("[oral] reload 页面以安装虚拟麦克风 hook……")
            try:
                player.reload(wait_until="domcontentloaded", timeout=60000)
            except Exception as e:
                print(f"[oral] reload: {str(e)[:60]}")
            time.sleep(10)
        course_data = json.loads(open("docs/course_full.json", encoding="utf-8").read())
        all_nodes = []
        def _walk(node, path):
            kids = node.get("children") or []
            all_nodes.append({"leaf": node.get("id"), "path": "/".join(path),
                              "name": re.sub("<[^>]+>", "", node.get("name") or "")[:40]})
            for k in kids:
                _walk(k, path + (k["id"],))
        for u in course_data["units"][:1]:
            _walk(u, (u["id"],))
        oral_nodes = all_nodes
        # 找包含 oral_personal_state 的节点:直接遍历 Speaking out / 个人陈述 类节点
        results = []
        targets = [n for n in oral_nodes
                   if len(n["path"].split("/")) >= 3]  # 合法路径(≥3段,非法短路径会崩SPA)
        print(f"[oral] 探测 {len(targets)} 个候选节点(dry={dry})")
        oral_done = 0
        for n in targets:
            player.evaluate("(h) => { location.hash = h; }", f"#/{CID}/courseware/{n['path']}")
            time.sleep(8)
            player.evaluate(
                "() => document.querySelectorAll('.ant-modal-wrap,.ant-modal,.ant-modal-mask,[class*=modal]').forEach(e=>e.style.display='none')")
            time.sleep(2)
            ipub = next((f for f in player.frames if "ipub.unipus.cn" in f.url), None)
            if ipub is None:
                continue
            # 滚动整页触发懒加载渲染(题目 box 分批渲染)
            for _ in range(10):
                ipub.evaluate("() => window.scrollBy(0, 1200)")
                time.sleep(0.6)
            # 直接找 oral 组件(data-ipublish-question-type 元素,不必是 answer_questionBox)
            found = ipub.evaluate(
                """() => {
                    const out = [];
                    document.querySelectorAll('[data-ipublish-question-type="oral_personal_state"]')
                        .forEach(el => {
                            const comp = el.closest('[class*="oral-personal-state"]');
                            const blk = el.closest('[class*="questionBlockNode"]');
                            if (comp && comp.offsetParent !== null) {
                                out.push({stem: (el.parentElement && el.parentElement.innerText || '')
                                          .trim().slice(0, 300)});
                            }
                        });
                    return out;
                }""")
            for o in found:
                if args.limit and (not dry) and oral_done >= args.limit:
                    print(f"  [limit] 已达本次录音提交上限 {args.limit}。")
                    break
                print(f"---- oral [{o['stem'][:50]}] ----")
                r = answer_oral_block(player, ipub, None, o["stem"], cfg, dry=dry)
                results.append(r)
                if r.get("ok") and not dry:
                    oral_done += 1
                results.append(r)
                for s in r["steps"]:
                    print(f"    · {s}")
                if not dry:
                    sleep_log(random.uniform(30, 50), "口语题间隔(防风控)")
        ok = sum(1 for r in results if r.get("ok"))
        progress_note(f"oral: {len(results)} 题处理(ok={ok},dry={dry})。")
        st = load_state()
        st.setdefault("oral_done", len(results))
        save_state(st)
        print(f"[oral] 完成 {len(results)} 题(ok={ok})")
        release_browser(pw)
        return 0
    finally:
        release_lock()


def main(argv=None):
    ap = argparse.ArgumentParser(description="uc oral")
    ap.add_argument("--commit", action="store_true", help="真实录音提交(默认 dry-run)")
    ap.add_argument("--all", action="store_true", help="探测全部节点(默认只探测讨论/陈述类)")
    ap.add_argument("--limit", type=int, default=0, help="commit 模式最多录音题数")
    a = ap.parse_args(argv)
    return cmd_oral(a)


if __name__ == "__main__":
    main()
