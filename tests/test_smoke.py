#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""冒烟测试(纯逻辑,不开浏览器、不发请求)。

运行: python -m unittest discover -s tests -v
在线只读检查(需已完成 uc login)单独放 test_online.py,会话无效自动 skip。
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))


class TestPace(unittest.TestCase):
    """uc_common 节奏与状态(纯逻辑)。"""

    def test_rnd_in_range(self):
        from uc_common import rnd
        for _ in range(200):
            v = rnd(30, 50)
            self.assertGreaterEqual(v, 30)
            self.assertLessEqual(v, 50)

    def test_rnd_zero_span(self):
        from uc_common import rnd
        self.assertEqual(rnd(7, 7), 7)

    def test_sleep_log_short(self):
        from uc_common import sleep_log
        sleep_log(0.2, "smoke")   # 应在 ~1s 内返回,不卡 10 分钟上限

    def test_state_roundtrip_and_corrupt_recovery(self):
        import uc_common as C
        with tempfile.TemporaryDirectory() as td:
            old = C.STATE_PATH
            try:
                C.STATE_PATH = Path(td) / "state.json"
                st = C.load_state()
                self.assertEqual(st["units"], [])
                st["units"] = [{"title": "u1", "nodes": [{"id": 1, "complete": False}]}]
                C.save_state(st)
                st2 = C.load_state()
                self.assertEqual(st2["units"][0]["nodes"][0]["id"], 1)
                self.assertTrue(st2["updated_at"])
                # 损坏恢复
                C.STATE_PATH.write_text("{broken json", encoding="utf-8")
                st3 = C.load_state()
                self.assertEqual(st3["units"], [])
            finally:
                C.STATE_PATH = old

    def test_lock_stale_takeover(self):
        import uc_common as C
        with tempfile.TemporaryDirectory() as td:
            old = C.LOCK_PATH
            try:
                C.LOCK_PATH = Path(td) / ".lock"
                C.LOCK_PATH.write_text(json.dumps({"pid": "x", "ts": 1}), encoding="utf-8")  # 极旧
                self.assertTrue(C.acquire_lock())   # 陈旧锁应被接管
                C.release_lock()
                self.assertFalse(C.LOCK_PATH.exists())
            finally:
                C.LOCK_PATH = old


class TestQuizLogic(unittest.TestCase):
    """uc_quiz 纯逻辑:题干 hash / review 产出 / GLM 未配置行为。"""

    def test_question_key_normalization(self):
        from uc_quiz import question_key
        a = question_key('What does the author mean by "cultural shock"?')
        b = question_key("What  does  the author mean by cultural shock？？")
        c = question_key("完全不同的题干")
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)

    def test_glm_answer_no_key_returns_none(self):
        from uc_quiz import glm_answer
        cfg = {"llm": {"providers": [{"name": "glm", "api_key": ""}]}}
        q = {"type": "single", "stem": "Pick one", "options": ["A1", "B2", "C3"]}
        self.assertIsNone(glm_answer(q, cfg))

    def test_write_review_dry_run(self):
        from uc_quiz import write_review
        with tempfile.TemporaryDirectory() as td:
            import uc_quiz as Q
            old = Q.REVIEW_PATH
            try:
                Q.REVIEW_PATH = Path(td) / "quiz_review.md"
                out = write_review([{"key": "u1/u1g2", "name": "t1", "questions": [
                    {"type": "single", "stem": "s?", "options": [{"text": "x"}, {"text": "y"}],
                     "final_answer": {"kind": "choice", "pick": "0"}, "basis": "glm:glm"}]}],
                    dry=True)
                text = out.read_text(encoding="utf-8")
                self.assertIn("DRY-RUN", text)
                self.assertIn("u1/u1g2", text)
                self.assertIn('"pick": "0"', text)
            finally:
                Q.REVIEW_PATH = old


class TestBrowserLogic(unittest.TestCase):
    """uc_browser 纯逻辑:Cookie 名匹配 / 渠道探测(不真开浏览器)。"""

    def test_token_cookie_re_matches(self):
        from uc_browser import _TOKEN_COOKIE_RE
        self.assertTrue(_TOKEN_COOKIE_RE.search("AUTHORIZATION"))
        self.assertFalse(_TOKEN_COOKIE_RE.search("JSESSIONID"))   # 容器会话不算凭据
        self.assertTrue(_TOKEN_COOKIE_RE.search("x-token-abc"))

    def test_login_url_re(self):
        from uc_browser import _LOGIN_URL_RE
        self.assertTrue(_LOGIN_URL_RE.search("https://pass.unipus.cn/sso/login"))
        self.assertFalse(_LOGIN_URL_RE.search("https://u.unipus.cn/index.html"))

    def test_edge_channel_found(self):
        from uc_browser import _edge_channel
        self.assertIn(_edge_channel(), ("msedge", "chrome", None))


class TestCapture(unittest.TestCase):
    """ResponseCapture 数据结构(不真开浏览器)。"""

    def test_capture_save_and_filter(self):
        from uc_browser import ResponseCapture
        cap = ResponseCapture(keywords=["heartbeat"])
        cap.items.append({"ts": "t", "method": "POST", "url": "https://x/heartbeat",
                          "status": 200, "content_type": "application/json",
                          "post_data": "{}", "body": "{}"})
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "cap.json"
            self.assertEqual(cap.save(p), 1)
            d = json.loads(p.read_text(encoding="utf-8"))
            self.assertEqual(d[0]["url"], "https://x/heartbeat")


class TestCli(unittest.TestCase):
    """uc.py 命令分发。"""

    def test_main_help(self):
        import io
        import contextlib
        import uc
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            try:
                uc.main(["--help"])
            except SystemExit:
                pass
        self.assertIn("login", buf.getvalue())
        self.assertIn("recon", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
