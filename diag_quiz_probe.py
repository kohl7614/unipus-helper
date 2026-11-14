#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""quiz 探针:页面内 fetch 章节内容+summary,解密,检查是否直供答案。"""
import base64
import json
import re

from uc_browser import open_browser, release_browser

CID = "course-v3:8d1e3b52700416e+cjyyzhstsjc+20260622"
OPEN_ID = "be8362d608d149c6a351e09109e6e14b"


def decrypt_content(content_hex: str, k: str):
    from Crypto.Cipher import AES
    key = f"1a2b3c4d{k}".encode("utf-8")
    key = key.ljust(16 if len(key) <= 16 else 32, b"\0")
    raw = bytes.fromhex(content_hex[7:])
    text = AES.new(key, AES.MODE_ECB).decrypt(raw).decode("utf-8", "replace").rstrip("\0").strip()
    return json.loads(text)


def main():
    tok = json.loads(open("docs/tokens_live.json", encoding="utf-8").read())
    pw, ctx, page = open_browser()
    player = next((p for p in ctx.pages if "_ipublishpc_default" in p.url), None)
    tree = json.loads(open("docs/course_tree.json", encoding="utf-8").read())
    u1 = tree["units"][0]
    # 依次试 u1 各节的 content+summary
    JS = '''async (args) => {
        const h = {Authorization: args.auth, 'X-Annotator-Auth-Token': args.annotator};
        const cid = args.cid, oid = args.oid, sec = args.sec;
        const out = {};
        const rc = await fetch('/course/api/v3/content/' + cid + '/' + sec + '/default/',
            {credentials: 'include', headers: h});
        out.content_status = rc.status;
        out.content = await rc.text();
        const rs = await fetch('/course/api/pc/summary/' + cid + '/' + sec + '/default/',
            {credentials: 'include', headers: h});
        out.summary_status = rs.status;
        out.summary = await rs.text();
        return out;
    }'''
    results = {}
    for sec in [c["id"] for c in u1["children"]][:5]:
        r = player.evaluate(JS, {"auth": tok["auth"], "annotator": tok["annotator"],
                                 "cid": CID, "oid": OPEN_ID, "sec": sec})
        entry = {"content_status": r["content_status"], "summary_status": r["summary_status"]}
        try:
            cj = json.loads(r["content"])
            data = cj.get("data") or cj
            if data.get("content") and data.get("k"):
                plain = decrypt_content(data["content"], data["k"])
                s = json.dumps(plain, ensure_ascii=False)
                has_ans = bool(re.search(r'"(answer|correctAnswer|answerList|isRight|right_answer)"', s))
                entry["decrypted_len"] = len(s)
                entry["has_answer_fields"] = has_ans
                entry["keys"] = list(plain.keys())[:12]
                if has_ans:
                    m = re.search(r'.{0,120}(answer|correctAnswer)[^,]{0,200}', s)
                    entry["answer_sample"] = m.group(0)[:300] if m else ""
            else:
                entry["content_keys"] = list((cj.get("data") or cj).keys())[:10]
        except Exception as e:
            entry["dec_err"] = f"{type(e).__name__}: {str(e)[:80]}"
        try:
            sj = json.loads(r["summary"])
            entry["summary_keys"] = list((sj.get("summary") or sj.get("rt") or sj).keys())[:10]
        except Exception as e:
            entry["summary_err"] = str(e)[:80]
        results[sec] = entry
        print(f"{sec}: {json.dumps(entry, ensure_ascii=False)[:420]}")
    with open("recon_dump/quiz_probe.json", "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    print("→ recon_dump/quiz_probe.json")
    release_browser(pw)


if __name__ == "__main__":
    main()
