#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""多 AI 供应商统一调用(GLM 优先,DeepSeek 兜底)
config.json 配置:
  "llm": {"providers": [
      {"name": "glm",      "api_key": "sk-xxx"},
      {"name": "deepseek", "api_key": "sk-yyy"}
  ]}
任一家给 key 就启用;按顺序尝试,失败自动切下一家。
两家都是 OpenAI 兼容的 chat/completions 协议。
"""
from __future__ import annotations

import json
import urllib.request

BUILTIN = {
    "glm": {
        "url": "https://open.bigmodel.cn/api/paas/v4/chat/completions",
        "model": "glm-4-flash",
    },
    "deepseek": {
        "url": "https://api.deepseek.com/chat/completions",
        "model": "deepseek-chat",
    },
}


def configured_providers(cfg: dict) -> list:
    """返回 [{"name","url","model","api_key"}] 只含有 key 的。"""
    out = []
    for p in ((cfg.get("llm") or {}).get("providers")) or []:
        name = (p.get("name") or "").lower()
        key = (p.get("api_key") or "").strip()
        if name in BUILTIN and key:
            out.append({"name": name, "api_key": key,
                        "url": BUILTIN[name]["url"],
                        "model": p.get("model") or BUILTIN[name]["model"]})
    # 兼容旧配置:顶层 api_key 视为 glm
    legacy = (cfg.get("api_key") or "").strip()
    if legacy and not any(x["name"] == "glm" for x in out):
        out.insert(0, {"name": "glm", "api_key": legacy,
                       "url": BUILTIN["glm"]["url"], "model": cfg.get("model") or "glm-4-flash"})
    return out


def ask_llm(messages: list, cfg: dict, max_tokens: int = 500,
            temperature: float = 0.3, timeout: int = 60) -> tuple[str | None, str]:
    """按顺序尝试各供应商。返回 (文本, 供应商名);全失败返回 (None, '')。"""
    for p in configured_providers(cfg):
        body = json.dumps({"model": p["model"], "messages": messages,
                           "temperature": temperature, "max_tokens": max_tokens}
                          ).encode("utf-8")
        req = urllib.request.Request(p["url"], data=body, headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {p['api_key']}"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = json.loads(r.read().decode("utf-8"))
            text = (data["choices"][0]["message"]["content"] or "").strip()
            if text:
                return text, p["name"]
        except Exception as e:
            print(f"  [ai:{p['name']}] 调用失败:{str(e)[:100]}")
    return None, ""
