#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""U校园自动化助手 · recon:挂机抓包 + 逆向前端 JS → docs/recon.md

用法:
  uc recon --minutes N    挂机 N 分钟(0=一直抓,直到 docs/recon.stop 出现)
  uc recon --js-only      不开浏览器,只做「下载 JS chunk + 分析已有抓包」

人工配合:挂机期间,请在浏览器里手动打开 一门课程 → 一个单元,
  点开视频/课件/测验等各类节点各一次,让脚本抓全接口。

产出:
  recon_dump/capture_full.json   全量 JSON 接口样本
  recon_dump/js/*.js             前端 webpack chunk(供 grep 接口字面量)
  recon_dump/analysis.json       自动汇总(域名/路径/分类)
  docs/recon.md                  结论骨架(细节由执行者分析后回填)
"""
from __future__ import annotations

import argparse
import json
import re
import time
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlparse

from uc_common import BASE, DOCS, RECON_DUMP, UA, acquire_lock, load_config, progress_note, release_lock
from uc_browser import (ResponseCapture, open_browser, persist_session_cookies,
                        release_browser, repair_cookie_attributes,
                        server_session_alive, wait_for_login, wait_url_stable)

STOP_FLAG = DOCS / "recon.stop"

# 接口语义分类(按路径关键词,用于 recon.md 初分)
CATEGORIES = {
    "structure": r"course|unit|chapter|section|node|catalog|tree|directory|syllabus|resource|book|lesson",
    "heartbeat": r"heartbeat|progress|study|learn|record|track|report|log(?!in)|save|sync|behavior|watch|play",
    "quiz": r"quiz|test|exam|question|exercise|homework|paper|answer|assess|practice",
    "submit": r"submit|commit|send|upload|finish|complete|answer",
    "captcha": r"captcha|verify|checkcode|risk|slider|slidercaptcha|geetest",
    "user": r"user|login|auth|account|profile|me|student",
}
JS_URL_RE = re.compile(r"https?://[^\s\"'()<>]+?\.js(?:\?[^\s\"'()<>]*)?")


def fetch(url: str, headers: dict | None = None, timeout: int = 30) -> bytes:
    import requests
    h = {"User-Agent": UA, "Referer": "https://u.unipus.cn/"}
    if headers:
        h.update(headers)
    r = requests.get(url, headers=h, timeout=timeout)
    r.raise_for_status()
    return r.content


def js_only(cfg: dict):
    """从已有抓包 dump 提取 JS URL 下载,再跑分析。"""
    cap_path = RECON_DUMP / "capture_full.json"
    urls: set[str] = set()
    if cap_path.exists():
        data = json.loads(cap_path.read_text(encoding="utf-8"))
        for it in data:
            urls.update(JS_URL_RE.findall((it.get("body") or "") + " " + (it.get("post_data") or "")))
            if ".js" in urlparse(it["url"]).path:
                urls.add(it["url"])
    out_dir = RECON_DUMP / "js"
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"[recon] 从抓包记录提取到 {len(urls)} 个 JS 候选,开始下载……")
    ok = 0
    for u in sorted(urls):
        name = re.sub(r"[^A-Za-z0-9._-]", "_", u.split("/")[-1].split("?")[0])[:80] or "chunk.js"
        try:
            (out_dir / name).write_bytes(fetch(u))
            ok += 1
        except Exception as e:
            print(f"  [js!] {name}: {e}")
        time.sleep(0.3)
    print(f"[ok] 已下载 {ok} 个 JS → recon_dump/js/")
    analyze_capture()


def analyze_capture():
    """汇总抓包:按域名计数、路径模式分类,写 analysis.json + recon.md 骨架。"""
    cap_path = RECON_DUMP / "capture_full.json"
    if not cap_path.exists():
        print("[recon!] 还没有 capture_full.json,先跑抓包挂机。")
        return
    data = json.loads(cap_path.read_text(encoding="utf-8"))
    by_host = Counter()
    paths_by_host: dict[str, set] = defaultdict(set)
    cat_paths: dict[str, set] = defaultdict(set)
    post_samples = []
    for it in data:
        u = urlparse(it["url"])
        host = u.netloc
        path = re.sub(r"/[0-9a-fA-F]{16,}", "/<hash>", u.path)      # 长十六进制 ID 归一
        path = re.sub(r"/\d{4,}", "/<id>", path)                    # 长数字 ID 归一
        by_host[host] += 1
        paths_by_host[host].add(f"{it['method']} {path}")
        for cat, pat in CATEGORIES.items():
            if re.search(pat, u.path, re.I):
                cat_paths[cat].add(f"{it['method']} {host}{path}")
        if it["method"] == "POST" and it.get("post_data"):
            post_samples.append({"url": it["url"], "post_data": it["post_data"][:600], "status": it["status"]})

    analysis = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "total_captured": len(data),
        "hosts": {h: n for h, n in by_host.most_common()},
        "paths_by_host": {h: sorted(v) for h, v in paths_by_host.items()},
        "categories": {c: sorted(v) for c, v in cat_paths.items()},
        "post_samples": post_samples[:200],
    }
    (RECON_DUMP / "analysis.json").write_text(
        json.dumps(analysis, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[ok] 分析完成:共 {len(data)} 条捕获,{len(by_host)} 个域名 → recon_dump/analysis.json")

    # recon.md 骨架(如已有完整结论则不覆盖)
    md = DOCS / "recon.md"
    if not md.exists():
        lines = ["# U校园 recon 结论", "", f"> 自动生成于 {analysis['generated_at']},细节由分析后回填。", "",
                 f"## 域名概览(共 {len(data)} 条捕获)", ""]
        for h, n in by_host.most_common():
            lines.append(f"- `{h}`: {n} 条")
        lines += ["", "## 分类接口清单", ""]
        for cat in ("structure", "heartbeat", "quiz", "submit", "captcha", "user"):
            lines.append(f"### {cat}")
            for p in sorted(cat_paths.get(cat, []))[:60]:
                lines.append(f"- `{p}`")
            lines.append("")
        md.write_text("\n".join(lines), encoding="utf-8")
        print(f"[ok] recon.md 骨架已生成 → {md}")


def cmd_recon(args):
    if getattr(args, "js_only", False):
        cfg = load_config()
        js_only(cfg)
        return 0
    if not acquire_lock():
        print("[recon!] 已有会话进程持锁,先停掉。")
        return 1
    cfg = load_config()
    if STOP_FLAG.exists():
        STOP_FLAG.unlink()
    try:
        pw, ctx, page = open_browser(extra_args=["--autoplay-policy=no-user-gesture-required"])
        cap = ResponseCapture(keywords=None)   # 全量收集
        for p in ctx.pages:
            cap.attach(p)
        ctx.on("page", lambda p: cap.attach(p))  # 新标签页自动纳入监控(认证弹窗可能开新标签)
        page.goto(cfg["home_url"], wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(4000)
        if not server_session_alive(page):
            print("[recon] 会话无效 → 就地等待人工登录(登录后自动固化并继续,浏览器全程不关)。")
            if not wait_for_login(page, 40 * 60):
                print("[recon!] 等待登录超时,退出(浏览器保持打开)。")
                release_browser(pw)
                return 1
            # 关键:等 SSO 跳转链走完(URL 稳定)再固化——固化太早=固化半套(教训见 progress)
            final = wait_url_stable(page)
            print(f"[recon] 登录跳转稳定: {final[:80]}")
            persist_session_cookies(page)
            repair_cookie_attributes(page)
            if not server_session_alive(page):
                print("[recon!] 固化后会话仍无效(游客态?),继续挂机但凭据可能不可用。")
        else:
            print("[recon] 会话有效。")
            persist_session_cookies(page)   # 顺手把当前会话刷进 profile
        print()
        print("=" * 56)
        print("recon 挂机抓包中。请在浏览器里手动操作:")
        print("  1. 打开一门课程 → 一个单元")
        print("  2. 点开 视频 / 文本课件 / 随堂练习 / 单元测验 各一次")
        print("  3. 让每个页面停留一会儿(视频播放几秒)")
        print("脚本记录全部网络请求,结束自动保存+分析。")
        print(f"结束方式:到时自动停({args.minutes} 分钟,0=不限)或创建 docs/recon.stop 文件。")
        print("=" * 56)
        deadline = time.time() + args.minutes * 60 if args.minutes else None
        tick, save_every, persist_every = 0, 30, 600
        while True:
            time.sleep(5)
            tick += 5
            if tick % save_every == 0:
                n = cap.save(RECON_DUMP / "capture_full.json")
                print(f"[recon] 已捕获 {n} 条(实时落盘)……")
            if tick % persist_every == 0:
                # 前端会滚动刷新 token:定期把当前会话 cookie 刷进 profile,
                # 任何时刻被杀最多丢 10 分钟内的刷新(2026-11-14 掉登录教训)
                persist_session_cookies(page)
            if STOP_FLAG.exists():
                print("[recon] 收到停止信号。")
                break
            if deadline and time.time() > deadline:
                print("[recon] 到达设定时长。")
                break
            try:  # 页面意外关闭时优雅退出
                _ = page.url
            except Exception:
                print("[recon!] 浏览器页面已关闭,结束抓包。")
                break
        n = cap.save(RECON_DUMP / "capture_full.json")
        print(f"[ok] 捕获完成,共 {n} 条 → recon_dump/capture_full.json")
        progress_note(f"recon: 抓包完成 {n} 条。")
        release_browser(pw)
        analyze_capture()
        return 0
    finally:
        release_lock()


def main(argv=None):
    ap = argparse.ArgumentParser(description="uc recon")
    ap.add_argument("--minutes", type=int, default=0)
    ap.add_argument("--js-only", action="store_true")
    return cmd_recon(ap.parse_args(argv))


if __name__ == "__main__":
    main()
