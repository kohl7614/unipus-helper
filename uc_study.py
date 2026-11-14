#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""U校园自动化助手 · study(uai/ipublish 新体系,页面驱动执行器)。

机制(实测 2026-11-14,recon.md §8):
  - 播放器页打开节点后,浏览器**自动**发 ipub readingtime/heartbeat(60s 周期)+
    action/finishNode(阅读完成)——心跳无需伪造,页面停留即计时长
  - 展示类节点(纯文本/视频)自动 pass;练习类节点需提交答案(交 quiz 流程)
  - 本执行器:枚举 leaf → 逐个导航(hash) → 停留(防风控节奏) → 读 pass → 断点续跑

前置:常驻浏览器(CDP)已登录,播放器页已打开(diag_course_after_login → 开始学习)。
"""
from __future__ import annotations

import argparse
import json
import re
import time

from uc_common import (acquire_lock, ensure_dirs, load_config, load_state,
                       progress_note, release_lock, save_state, sleep_log)
from uc_browser import open_browser, release_browser

CID = ""      # 从 config 读
OPEN_ID = ""


def strip_html(s: str) -> str:
    return re.sub(r"<[^>]+>", "", s or "").strip()


def collect_leaves(node, path: tuple, out: list):
    """递归课程树,收集叶子(无 children 或第 4 层),记录祖先链用于导航。"""
    nid = node.get("id")
    kids = node.get("children") or []
    if not kids or len(path) >= 3:
        out.append({"leaf": nid, "path": "/".join(path + (nid,)),
                    "name": strip_html(node.get("name"))[:60], "role": node.get("role")})
        return
    for k in kids:
        collect_leaves(k, path + (nid,), out)


def build_leaves(course_json_path=None, cfg=None):
    """从 docs/course_full.json 构建叶子清单(已落盘的完整课程树)。"""
    import re
    from pathlib import Path
    p = Path("docs/course_full.json")
    if not p.exists():
        return []
    course = json.loads(p.read_text(encoding="utf-8"))
    leaves = []
    for u in course["units"]:
        out = []
        collect_leaves(u, (u["id"],), out)
        for o in out:
            o["path"] = o["path"].replace(f"{u['id']}/", "", 1) if False else o["path"]
        leaves.append({"unit": u["id"], "name": strip_html(u.get("name")),
                       "leaves": out})
    return leaves


class StudyExecutor:
    """页面驱动执行器:导航 + 停留 + 进度核对。"""

    def __init__(self, player, tok, cfg):
        self.player = player
        self.tok = tok
        self.cfg = cfg

    def nav(self, path: str):
        hash_ = f"#/{CID}/courseware/{path}"
        self.player.evaluate("(h) => { location.hash = h; }", hash_)
        time.sleep(6)
        # 关弹窗
        self.player.evaluate(
            "() => document.querySelectorAll('.ant-modal-wrap,.ant-modal,.ant-modal-mask,"
            "[class*=modal]').forEach(e=>e.style.display='none')")
        time.sleep(2)

    def leaf_status(self, unit: str) -> dict:
        """读某 unit 全部 leaf 状态(duration/pass)。"""
        JS = '''async (args) => {
            const h = {Authorization: args.auth, 'X-Annotator-Auth-Token': args.annotator};
            const url = '/course/api/v2/course_progress/' + args.cid + '/' + args.unit + '/' + args.oid + '/default';
            const r = await fetch(url, {credentials: 'include', headers: h});
            const j = await r.json();
            const leafs = (j.rt || {}).leafs || {};
            return Object.fromEntries(Object.entries(leafs).map(
                ([k, v]) => [k, {d: v.duration || 0, pass: (v.state || {}).pass || 0}]));
        }'''
        return self.player.evaluate(JS, {"auth": self.tok["auth"],
                                         "annotator": self.tok["annotator"],
                                         "cid": CID, "oid": OPEN_ID, "unit": unit})

    def wait_stay(self, leaf_id: str, unit: str, stay_s: int):
        """停留 stay_s 秒(页面自动心跳),期间轮询 pass 状态。"""
        deadline = time.time() + stay_s
        passed = False
        while time.time() < deadline:
            time.sleep(10)
            st = self.leaf_status(unit)
            info = st.get(leaf_id) or {}
            if info.get("pass"):
                passed = True
                break
        return passed


def cmd_study(args):
    global CID, OPEN_ID
    cfg = load_config()
    CID = cfg["course_id"]
    OPEN_ID = cfg["open_id"]
    st = load_state()
    if not acquire_lock():
        print("[study!] 已有会话进程持锁。")
        return 1
    try:
        pw, ctx, page = open_browser()
        player = next((p for p in ctx.pages if "_ipublishpc_default" in p.url), None)
        if player is None:
            print("[study!] 无播放器页——先打开课程详情页点「开始学习」(diag_course_after_login.py)")
            release_browser(pw)
            return 1
        # token(route 拦截需 reload;页面已加载则先试内存里已有——直接用上次存的)
        try:
            tok = json.loads(open("docs/tokens_live.json", encoding="utf-8").read())
        except FileNotFoundError:
            print("[study!] 无 docs/tokens_live.json——先跑 diag_steal_token.py")
            release_browser(pw)
            return 1
        ex = StudyExecutor(player, tok, cfg)
        units = build_leaves()
        if not units:
            print("[study!] 课程树为空(先跑 diag_fetch_course / diag_headers 生成 course_full.json)")
            release_browser(pw)
            return 1
        st.setdefault("done_keys", [])
        done = set(st["done_keys"])
        total = sum(len(u["leaves"]) for u in units)
        print(f"[study] 课程 {cfg.get('student_name')} 总叶子 {total},已完成 {len(done)}")
        processed = 0
        pace = cfg["pace"]
        for u in units:
            for lf in u["leaves"]:
                key = f"{u['unit']}/{lf['leaf']}"
                if key in done:
                    continue
                if args.unit and u["unit"] != f"u{args.unit}":
                    continue
                print(f"---- {key} [{lf['name'][:40]}] ----")
                ex.nav(lf["path"])
                stay = min(70, max(35, (pace["page_min_wait"] + pace["page_max_wait"]) * 3))
                passed = ex.wait_stay(lf["leaf"], u["unit"], stay)
                if passed:
                    done.add(key)
                    st["done_keys"] = sorted(done)
                    st["last_run"] = {"last_key": key, "result": "pass"}
                    save_state(st)
                    processed += 1
                    print(f"  [ok] pass(累计 {len(done)}/{total})")
                else:
                    st["last_run"] = {"last_key": key, "result": "stay-done"}
                    save_state(st)
                    print(f"  [skip] 未即时 pass(练习类交 quiz/或需更长停留),继续")
                gap = __import__("random").uniform(pace["gap_min"], pace["gap_max"])
                sleep_log(gap, "节点间隔(防风控)")
                if args.max_nodes and processed >= args.max_nodes:
                    print(f"[study] 达到本次上限 {args.max_nodes}。")
                    break
            if args.max_nodes and processed >= args.max_nodes:
                break
        progress_note(f"study: 本次 {processed} 节,累计 {len(done)}/{total}。")
        release_browser(pw)
        return 0
    finally:
        release_lock()


def cmd_status(args):
    st = load_state()
    done = set(st.get("done_keys") or [])
    print(f"已完成 {len(done)} 叶子;last_run={st.get('last_run')}")
    for k in sorted(done)[-10:]:
        print("  ✓", k)
    return 0


def main(argv=None):
    ensure_dirs()
    ap = argparse.ArgumentParser(description="uc study")
    ap.add_argument("--unit", type=int, default=0, help="只跑第 N 单元(1-12)")
    ap.add_argument("--max-nodes", type=int, default=0)
    ap.add_argument("--loop", action="store_true")
    a = ap.parse_args(argv)
    if hasattr(a, "loop") and a.loop:
        while True:
            cmd_study(a)
            time.sleep(60)
    return cmd_study(a)


if __name__ == "__main__":
    import time
    main()
