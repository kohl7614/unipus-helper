#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查 user-info(含 schoolId/num)+ datalist 里的学校变体。"""
import json
import re

from uc_browser import open_browser, release_browser


def main():
    # 1. 学校列表变体
    s = open("recon_dump/selectSchool.html", encoding="utf-8").read()
    hits = re.findall(r'\{[^{}]*广东财经[^{}]*\}', s)
    print("datalist 中含'广东财经'的学校:")
    for h in hits:
        print("  ", h[:180])
    # 相似学校(防名单挂在简称/独立学院)
    for name in ("广东财经", "Guangdong University of Finance"):
        pass

    # 2. 页面内 fetch user-info(活会话上下文)
    pw, ctx, page = open_browser()
    page.wait_for_timeout(2000)
    r = page.evaluate(
        """async () => {
            const uid = document.cookie.match(/ucamUserId=([0-9a-f]+)/);
            const openId = uid ? uid[1] : '';
            const out = {openId};
            try {
                const resp = await fetch('https://ucamapi.unipus.cn/rpc/api/user-info?openId=' + openId
                    + '&source=0&callback=jsonp_x', {credentials: 'include'});
                out.status = resp.status;
                out.body = (await resp.text()).slice(0, 900);
            } catch (e) { out.err = String(e); }
            return out;
        }"""
    )
    print(json.dumps(r, ensure_ascii=False, indent=1)[:1100])
    release_browser(pw)


if __name__ == "__main__":
    main()
