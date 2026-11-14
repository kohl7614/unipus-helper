#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""U校园自动化助手 · 浏览器会话:启动 / 登录检测 / Cookie 固化 / 网络抓包。

登录与固化逻辑沿袭参考项目 youxueyuan_reply.py 的已验证实现(域名换 unipus,
平台差异:Windows 用 msedge channel;等待全部改为轮询,绝不 input())。
"""
from __future__ import annotations

import json
import re
import subprocess
import time
from datetime import datetime
from pathlib import Path

from uc_common import BASE, DOCS, RECON_DUMP, UA, ensure_dirs

PROFILE_DIR = BASE / "browser_data"
CDP_PORT = 9222
_CDP_URL = f"http://127.0.0.1:{CDP_PORT}"

# 登录凭据 Cookie 名模式(优学院=AUTHORIZATION/token;U校园 recon 后如有更精确名再收紧)。
# 不含裸 "session":JSESSIONID 等容器会话 Cookie 未登录时也存在,误报率高。
_TOKEN_COOKIE_RE = re.compile(r"authorization|token|userinfo|user_info|uid|ticket|identity", re.I)
_LOGIN_URL_RE = re.compile(r"passport|/login\b|/signin\b|sso|authserver", re.I)


def _edge_channel():
    import shutil
    if shutil.which("msedge") or \
            Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe").exists() or \
            Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe").exists():
        return "msedge"
    if Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe").exists():
        return "chrome"
    return None


def open_browser(extra_args: list | None = None, headless: bool = False):
    """连接**常驻**浏览器(CDP 9222);没有就启动一个独立 Edge 进程。

    架构(2026-11-14 根治):浏览器进程独立于脚本存在,脚本退出只断开连接,
    绝不关闭浏览器——U校园会话由前端滚动刷新 token,浏览器一关活会话就蒸发,
    profile 里固化的值随时可能作废。login/recon/study/quiz 全部共享这个实例。
    返回 (pw, ctx, page);结束请用 release_browser(pw),不要 ctx.close()。
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("未安装 playwright,请先执行: pip install playwright")
        raise SystemExit(1)
    pw = sync_playwright().start()
    browser = None
    try:
        browser = pw.chromium.connect_over_cdp(_CDP_URL, timeout=2000)
        print(f"[browser] 已连接常驻浏览器(CDP :{CDP_PORT})")
    except Exception:
        browser = None
    if browser is None:
        exe = None
        for cand in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                     r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
                     r"C:\Program Files\Google\Chrome\Application\chrome.exe"):
            if Path(cand).exists():
                exe = cand
                break
        if exe is None:
            raise RuntimeError("找不到 Edge/Chrome,请安装后重试")
        args = [exe, f"--remote-debugging-port={CDP_PORT}",
                f"--user-data-dir={PROFILE_DIR.resolve()}",
                "--no-first-run", "--no-default-browser-check",
                "--start-maximized", "--lang=zh-CN",
                "--autoplay-policy=no-user-gesture-required"] + list(extra_args or [])
        if headless:
            args.append("--headless=new")
        subprocess.Popen(args, cwd=str(BASE))
        for _ in range(60):
            time.sleep(0.5)
            try:
                browser = pw.chromium.connect_over_cdp(_CDP_URL, timeout=2000)
                break
            except Exception:
                continue
        if browser is None:
            raise RuntimeError(f"浏览器已启动但 CDP :{CDP_PORT} 连不上")
        print(f"[browser] 常驻浏览器已启动({'headless' if headless else '有头'},CDP :{CDP_PORT})")
    ctx = browser.contexts[0]
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    return pw, ctx, page


def release_browser(pw) -> None:
    """只断开 Playwright 连接,不关常驻浏览器。"""
    try:
        pw.stop()
    except Exception:
        pass


def logged_in_evidence(page) -> str:
    """返回登录凭据证据描述;空串=未检测到。证据会打印出来供诊断(U校园凭据
    存储位置待确认:cookie/localStorage/sessionStorage)。"""
    try:
        for c in page.context.cookies():
            if "unipus.cn" in (c.get("domain") or "") and \
                    _TOKEN_COOKIE_RE.search(c.get("name", "")) and \
                    len(c.get("value", "")) >= 20:
                return f"cookie:{c['name']}({len(c['value'])}B)"
        if _LOGIN_URL_RE.search(page.url or ""):
            return ""
        # localStorage / sessionStorage 兜底(参考项目同款 + sessionStorage 补充)
        ev = page.evaluate(
            """() => {
                const hit = (store, label) => {
                    try {
                        for (const k of Object.keys(store || {})) {
                            if (/(authorization|token|loginuser|userinfo|user_info|uid|ticket|jwt|sso)/i.test(k)
                                && (store.getItem(k) || '').length > 20) return label + ':' + k;
                        }
                    } catch (e) {}
                    return '';
                };
                return hit(localStorage, 'local') || hit(sessionStorage, 'session');
            }"""
        )
        return ev or ""
    except Exception:
        return ""


def looks_logged_in(page) -> bool:
    """登录凭据是决定性证据;URL 只在无凭据时用来排除。"""
    return bool(logged_in_evidence(page))


def backup_cookies(ctx, tag: str = "") -> Path:
    ensure_dirs()
    out = DOCS / f"cookies_backup{tag}.json"
    out.write_text(json.dumps(ctx.cookies(), ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def persist_session_cookies(page, days: int = 30) -> int:
    """固化**全部** unipus 域的会话级 Cookie(含 CAS TGC/ucamUserToken/ucamUserId/
    SSOExpireTime 等——U校园是 CAS SSO,登录态是一组会话 cookie,只固化 token 会孤立失效;
    2026-11-14 实测教训:前端会滚动刷新 token,旧 token 作废)。
    改写前备份;统一 expires=+30d / SameSite=None / Secure=True。"""
    backup_cookies(page.context)
    patched = []
    for c in page.context.cookies():
        dom = c.get("domain") or ""
        if "unipus.cn" not in dom:
            continue
        if c.get("expires", -1) in (-1, 0):   # 只固化会话级(持久的本来就存得住)
            patched.append({
                "name": c["name"], "value": c["value"],
                "domain": dom, "path": c.get("path", "/"),
                "expires": int(time.time()) + days * 86400,
                "httpOnly": c.get("httpOnly", False),
                "secure": True,
                "sameSite": "None",
            })
    if patched:
        page.context.add_cookies(patched)
        names = ",".join(p["name"] for p in patched)
        print(f"[login] 已固化 {len(patched)} 个会话 Cookie(30 天): {names[:120]}")
    else:
        print("[login] 无会话级 Cookie 需要固化(可能已全部持久)。")
    return len(patched)


def repair_cookie_attributes(page) -> int:
    """全部 unipus Cookie 用 SameSite=None/Secure=True 原值重写(跨子域失效坑)。"""
    patched = []
    for c in page.context.cookies():
        if "unipus.cn" in (c.get("domain") or ""):
            patched.append({
                "name": c["name"], "value": c["value"],
                "domain": c.get("domain", ""), "path": c.get("path", "/"),
                "expires": c.get("expires", -1),
                "httpOnly": c.get("httpOnly", False),
                "secure": True,
                "sameSite": "None",
            })
    if patched:
        page.context.add_cookies(patched)
        print(f"[login] 已重写 {len(patched)} 个 unipus Cookie 属性(SameSite=None)。")
    return len(patched)


def restore_cookies(ctx, backup: Path) -> bool:
    try:
        ctx.add_cookies(json.loads(backup.read_text(encoding="utf-8")))
        return True
    except Exception as e:
        print(f"[login!] Cookie 回滚失败: {e}")
        return False


def wait_url_stable(page, settle_s: float = 10, poll: float = 1.0, max_s: float = 60) -> str:
    """等 URL 跳转稳定(SSO 登录后会连跳几次才种齐全套 cookie),返回最终 URL。
    login 固化必须在 URL 稳定之后(2026-11-14 教训:检测到 token 就固化=固化半套)。"""
    last, stable_for = "", 0.0
    deadline = time.time() + max_s
    while time.time() < deadline:
        url = page.url or ""
        if url == last:
            stable_for += poll
            if stable_for >= settle_s:
                return url
        else:
            last, stable_for = url, 0.0
        time.sleep(poll)
    return last


def server_session_alive(page) -> bool:
    """服务端会话验证(三重):
    1. 凭据证据存在(cookie/localStorage/sessionStorage)
    2. URL 未被踢到登录域/登录页
    3. 页面文本无游客态特征(右上角"登录 注册"按钮——固化的死 token 也满足 1,
       但前端调 API 全 401 会渲染游客首页,2026-11-14 教训)"""
    if not logged_in_evidence(page):
        return False
    if _LOGIN_URL_RE.search(page.url or ""):
        return False
    try:
        head = re.sub(r"\s+", " ", page.inner_text("body")[:600])
        if re.search(r"登录\s*注册", head):
            return False
        if "获取公告失败" in head and "一站式" in head:   # 游客门户页特征
            return False
    except Exception:
        pass
    return True


def wait_for_login(page, timeout_s: int, poll_s: int = 5) -> bool:
    """轮询等待人工登录(绝不 input()。通宵任务硬约束)。返回是否检测到登录。"""
    print()
    print("=" * 56)
    print("请在弹出的浏览器窗口里登录 U校园(账号密码/扫码均可)。")
    print(f"脚本每 {poll_s}s 轮询一次,最多等 {timeout_s // 60} 分钟,登录成功自动继续。")
    print("=" * 56)
    deadline = time.time() + timeout_s
    n = 0
    while time.time() < deadline:
        # 用 server_session_alive(含页面文本判定):固化的死 token 也能通过纯 evidence 检测
        if server_session_alive(page):
            # 连续 3 次确认(间隔 2s),防瞬时误报
            stable = True
            for _ in range(2):
                time.sleep(2)
                if not server_session_alive(page):
                    stable = False
                    break
            if stable:
                print(f"\n[login] 检测到有效会话(第 {n} 次轮询): {logged_in_evidence(page)}")
                return True
        time.sleep(poll_s)
        n += 1
        if n % 12 == 0:  # 约每分钟一次进度提示
            left = int((deadline - time.time()) / 60)
            print(f"[login] 等待人工登录中…(剩余约 {left} 分钟,当前页面: {page.url[:60]})")
    print("[login!] 等待登录超时。")
    return False


# ---------------------------------------------------------------- 抓包(recon)

class ResponseCapture:
    """收集 JSON 响应样本(方法/URL/状态/请求体/响应体截断)。供 uc recon 使用。"""

    def __init__(self, keywords: list[str] | None = None, body_limit: int = 4000):
        self.items: list[dict] = []
        self.keywords = [k.lower() for k in (keywords or [])]
        self.body_limit = body_limit

    def attach(self, page):
        page.on("response", self._on_response)

    def _on_response(self, resp):
        try:
            req = resp.request
            url = resp.url
            low = url.lower()
            if self.keywords and not any(k in low for k in self.keywords):
                return
            ct = (resp.headers or {}).get("content-type", "")
            body = ""
            if "json" in ct.lower():
                try:
                    body = resp.text()[: self.body_limit]
                except Exception:
                    body = "<binary/failed>"
            elif "javascript" in ct.lower() or low.endswith(".js"):
                body = "<js>"
            self.items.append({
                "ts": datetime.now().isoformat(timespec="seconds"),
                "method": req.method,
                "url": url,
                "status": resp.status,
                "content_type": ct,
                "post_data": (req.post_data or "")[: self.body_limit],
                "body": body,
            })
        except Exception:
            pass

    def save(self, path: Path) -> int:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.items, ensure_ascii=False, indent=2), encoding="utf-8")
        return len(self.items)
