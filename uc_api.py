#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""U校园自动化助手 · API 客户端(社区接口逆向 + 自有抓包,详见 docs/recon.md)。

域:
  u.unipus.cn      认证/绑定/getToken
  ucontent.unipus.cn  课程树/加密内容/提交/WS 心跳(鉴权 X-Annotator-Auth-Token)
  ucamapi.unipus.cn   用户信息(含学号)
"""
from __future__ import annotations

import base64
import json
import time

import requests

from uc_common import UA, rnd, sleep_log


def open_session(cfg: dict):
    """从**常驻浏览器**(CDP)导出 Cookie → 构建客户端(纯 API 模式,不开新浏览器)。
    要求常驻浏览器已登录(recon/login 先跑);返回 UcApi 或 None。"""
    try:
        from uc_browser import open_browser, release_browser
        pw, ctx, page = open_browser(headless=False)
        cookies = ctx.cookies()
        has_token = any(c.get("name", "").lower() in ("authorization", "token", "ucamusertoken")
                        and len(c.get("value", "")) > 20 for c in cookies)
        api = UcApi(cookies)
        release_browser(pw)
        if not has_token:
            print("[api!] 常驻浏览器里没有凭据 Cookie(先跑 uc login / uc recon 登录)。")
            return None
        return api
    except Exception as e:
        print(f"[api!] 从常驻浏览器导出会话失败: {e}")
        return None


def decrypt_content(content: str, k: str) -> dict:
    """U校园章节内容解密:AES-ECB,key='1a2b3c4d{k}' 补零,密文=content[7:] hex。
    (tool_decrypt.py 模式;pycryptodome)"""
    from Crypto.Cipher import AES
    key = f"1a2b3c4d{k}".encode("utf-8")
    if len(key) <= 16:
        key = key.ljust(16, b"\0")
    else:
        key = key.ljust(32, b"\0")
    raw = bytes.fromhex(content[7:])
    text = AES.new(key, AES.MODE_ECB).decrypt(raw).decode("utf-8", "replace").rstrip("\0").strip()
    return json.loads(text)


class UcApi:
    """基于浏览器 Cookie 的直连客户端。"""

    def __init__(self, cookies: list[dict], domain_filter: str = "unipus.cn"):
        parts, self.token = [], ""
        for c in cookies:
            if domain_filter in (c.get("domain") or ""):
                parts.append(f"{c['name']}={c['value']}")
                name = c.get("name", "").lower()
                if name in ("authorization", "token") and len(c.get("value", "")) > 20:
                    self.token = c["value"]
        self.cookie_header = "; ".join(parts)
        self.headers = {
            "User-Agent": UA,
            "Origin": "https://u.unipus.cn",
            "Referer": "https://u.unipus.cn/",
            "Cookie": self.cookie_header,
            "X-Requested-With": "XMLHttpRequest",
            "Accept": "application/json, text/plain, */*",
        }
        if self.token:
            self.headers["Authorization"] = self.token
        self.session = requests.Session()
        self.session.headers.update(self.headers)
        self.annotator_token = None
        self.open_id = ""          # = ucamUserId cookie 值
        self.school_id = ""        # binding 后确定
        for c in cookies:
            if c.get("name") == "ucamUserId":
                self.open_id = c["value"]

    # ------------------------------------------------------------ 底层请求

    def _request(self, method: str, url: str, payload=None, form=None,
                 timeout: int = 30, headers: dict | None = None):
        """3 次线性退避;4xx/5xx 返回 {} 不抛;限流信号(code=2)自动休息 30~50s。"""
        data = None
        h = dict(headers or {})
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            h.setdefault("Content-Type", "application/json")
        elif form is not None:
            data = "&".join(f"{k}={requests.utils.quote(str(v), safe='')}" for k, v in form.items()).encode()
            h.setdefault("Content-Type", "application/x-www-form-urlencoded")
        for attempt in range(3):
            try:
                r = self.session.request(method, url, data=data, headers=h, timeout=timeout)
                if r.status_code >= 400:
                    print(f"  [api!] {method} {url[:80]} HTTP {r.status_code}")
                    return {}
                body = r.json()
                if isinstance(body, dict) and body.get("code") in (2, "2"):
                    wait = rnd(30, 50)
                    print(f"  [api!] 限流信号 code=2,休息 {wait:.0f}s")
                    sleep_log(wait, "限流退避")
                    continue
                return body
            except requests.RequestException as e:
                print(f"  [api!] {method} {url[:80]} 重试{attempt+1}: {e}")
                time.sleep(2 * (attempt + 1))
            except json.JSONDecodeError:
                print(f"  [api!] {method} {url[:80]} 非JSON响应(可能被拦截/重定向)")
                return {}
        return {}

    def get(self, url: str, **kw):
        return self._request("GET", url, **kw)

    def post(self, url: str, payload=None, form=None, **kw):
        return self._request("POST", url, payload=payload, form=form, **kw)

    # ------------------------------------------------------------ 认证墙

    def binding_valid(self, num: str, name: str, school_id: str, type_: int = 1) -> dict:
        """学籍认证验证(明文表单;成功格式未知,失败 code=2)。"""
        return self.post(
            f"https://u.unipus.cn/user/sso/binding/valid?school_id={school_id}",
            form={"type": type_, "num": num, "name": name})

    # ------------------------------------------------------------ 会话/鉴权

    def get_annotator_token(self) -> str | None:
        """X-Annotator-Auth-Token(ucontent 域鉴权)。被认证墙拦时返回 None。"""
        r = self.get(f"https://u.unipus.cn/user/data/getToken?_={int(time.time()*1000)}")
        token = r.get("token")
        if token:
            self.annotator_token = token
            self.session.headers["X-Annotator-Auth-Token"] = token
        return token

    def get_user_info(self) -> dict | None:
        """ucamapi 用户信息(含 num=学号/schoolName)。openId 默认取 ucamUserId cookie。"""
        r = self.get("https://ucamapi.unipus.cn/rpc/api/user-info",
                     params={"openId": self.open_id, "source": "0"},
                     headers={"Referer": "https://u.unipus.cn/"})
        if isinstance(r, dict):
            return r.get("rs") or r
        return None

    # ------------------------------------------------------------ 课程结构(ucontent)

    def _u(self, path: str) -> str:
        return f"https://ucontent.unipus.cn{path}"

    def course_progress(self, tutorial_id: str, unit: str = "_") -> dict:
        """课程单元树(unit='_')或单元内章节(unit='u1')。"""
        return self.get(self._u(
            f"/course/api/v2/course_progress/{tutorial_id}/{unit}/{self.open_id}/default/"))

    def section_content(self, tutorial_id: str, section: str) -> dict:
        """章节内容(加密)。返回解密后的 dict;失败返回 {{}}。"""
        r = self.get(self._u(f"/course/api/v3/content/{tutorial_id}/{section}/default/"))
        data = r.get("data") or r
        try:
            return decrypt_content(data["content"], data["k"])
        except Exception as e:
            print(f"  [decrypt!] {section}: {e}")
            return {}

    def section_summary(self, tutorial_id: str, section: str) -> dict:
        """章节统计(indexMap/qid/rules/record_version)。"""
        r = self.get(self._u(f"/course/api/pc/summary/{tutorial_id}/{section}/default/"))
        return r.get("summary") or r

    def submit_answers(self, tutorial_id: str, section: str, answers: dict) -> dict:
        """提交答案(answers 结构见 recon.md §5;调用方先 dry-run)。"""
        return self.post(self._u(f"/course/api/v3/submit/{tutorial_id}/{section}/"),
                         payload=answers)

    def student_courses(self) -> list[dict] | None:
        """/user/student HTML 解析课程列表(认证墙通过后才可用)。"""
        try:
            r = self.session.get("https://u.unipus.cn/user/student", timeout=30)
        except Exception:
            return None
        if r.status_code != 200 or "newIndex" in r.url:
            return None   # 被认证墙拦
        try:
            from bs4 import BeautifulSoup
        except ImportError:
            print("[api!] 需要 bs4: pip install beautifulsoup4 lxml")
            return None
        html = BeautifulSoup(r.text, "html.parser")
        out = []
        for div in html.find_all("div", class_="class-content"):
            try:
                out.append({
                    "class_name": div.find("span", class_="class-name").string,
                    "course_url": div.find("span", class_="hideurl").string,
                    "course_name": div.find("div", class_="my_course_name").string,
                    "tutorial_id": div.find("div", class_="my_course_item ite").get("tutorialid"),
                })
            except Exception:
                continue
        return out

    # ------------------------------------------------------------ 冒烟

    def smoke_check(self) -> bool:
        """活会话冒烟:getToken 拿到 JSON token 即服务端认可(被认证墙拦会返回 HTML)。"""
        return bool(self.get_annotator_token())
