#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""提取认证 iframe(/toBingding)的完整 JS,分析提交逻辑。"""
import re

from uc_browser import open_browser, release_browser


def main():
    pw, ctx, page = open_browser()
    page.wait_for_timeout(2000)
    for f in page.frames:
        if "toBingding" in f.url:
            srcs = f.evaluate("() => Array.from(document.querySelectorAll('script[src]')).map(s => s.src)")
            inline = f.evaluate(
                "() => Array.from(document.querySelectorAll('script:not([src])')).map(s => s.textContent)")
            js = "\n\n/*===== inline =====*/\n\n".join(inline)
            with open("recon_dump/toBingding_frame.js", "w", encoding="utf-8") as fh:
                fh.write("\n".join(f"/*SRC: {u} */" for u in srcs) + "\n\n" + js)
            print(f"frame: {len(srcs)} 个外链 JS, inline {len(js)}B → recon_dump/toBingding_frame.js")
            for u in srcs:
                print(f"  [src] {u[:110]}")
            for m in re.finditer(r"[^\n]*(ajax|url|\.post|\.get|valid|type|data\s*[:=])[^\n]*", js, re.I):
                line = m.group(0).strip()[:200]
                if line and not line.startswith("//"):
                    print(" ", line)
    release_browser(pw)


if __name__ == "__main__":
    main()
