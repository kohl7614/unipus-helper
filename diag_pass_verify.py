#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""逐单元导航,捕获页面原生 course_progress 响应 → 解析真实 pass。"""
import json
import time

from uc_browser import open_browser, release_browser

CID = "course-v3:8d1e3b52700416e+cjyyzhstsjc+20260622"

# 每单元一个合法视图(触发该单元的 progress 请求)
VIEWS = {
    1: "u1/u1g15/u1g16", 2: "u2/u2g63/u2g64", 3: "u3/u3g99/u3g100",
    4: "u4/u4g145/u4g146", 5: "u5/u5g194/u5g195", 6: "u6/u6g236/u6g237",
    7: "u7/u7g281/u7g282", 8: "u8/u8g326/u8g327", 9: "u9/u9g462/u9g463",
    10: "u10/u10g561/u10g562", 11: "u11/u11g611/u11g612", 12: "u12/u12g676/u12g677",
}


def main():
    pw, ctx, page = open_browser()
    player = next((p for p in ctx.pages if "_ipublishpc_default" in p.url), None)
    captured = {}

    def on_resp(resp):
        try:
            u = resp.url
            if "course_progress" in u and "/u" in u.split("?")[0]:
                # 提取 unit
                parts = u.split("course_progress")[-1].split("/")
                unit = None
                for i, p in enumerate(parts):
                    if p.startswith("u") and p[1:].isdigit() and i > 0:
                        unit = p
                        break
                if unit and unit not in captured:
                    captured[unit] = resp.text()
        except Exception:
            pass

    player.on("response", on_resp)
    for i, v in VIEWS.items():
        player.evaluate("(h) => { location.hash = h; }", f"#/{CID}/courseware/{v}")
        time.sleep(8)
    time.sleep(6)
    print(f"[捕获] {len(captured)} 个单元的进度响应")
    total_p = total_t = 0
    for i in range(1, 13):
        key = f"u{i}"
        body = captured.get(key)
        if not body:
            print(f"  {key}: (未捕获)")
            continue
        try:
            leafs = (json.loads(body).get("rt") or {}).get("leafs") or {}
            passed = [k for k, v in leafs.items() if (v.get("state") or {}).get("pass")]
            total_p += len(passed)
            total_t += len(leafs)
            print(f"  {key}: {len(passed)}/{len(leafs)} {passed[:8]}")
        except Exception as e:
            print(f"  {key}: 解析失败 {str(e)[:50]}")
    print(f"\n合计: {total_p}/{total_t}")
    release_browser(pw)


if __name__ == "__main__":
    main()
