#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""在线只读冒烟检查(可重复执行,不发写请求)。

前提:已完成 uc login(browser_data 会话有效);无效则 skip,不算失败。
运行: python -m unittest tests.test_online -v
"""
from __future__ import annotations

import unittest

from uc_common import load_config


class TestOnlineReadonly(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from uc_api import open_session
        cls.cfg = load_config()
        cls.api = open_session(cls.cfg)

    def test_session_valid(self):
        if self.api is None:
            self.skipTest("browser_data 无有效会话(先跑 uc login)")
        self.assertTrue(self.api.cookie_header, "应至少携带一个 unipus Cookie")

    def test_cookie_count(self):
        if self.api is None:
            self.skipTest("browser_data 无有效会话(先跑 uc login)")
        # 会话 Cookie 数量(固化后应 > 0);具体接口校验 recon 后补充
        self.assertGreaterEqual(self.api.cookie_header.count("="), 1)


if __name__ == "__main__":
    unittest.main()
