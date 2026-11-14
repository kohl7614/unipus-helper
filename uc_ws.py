#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""U校园学习时长心跳(WebSocket,recon.md §4;社区 tool_ws.py 模式)。

风险提示:直发心跳在 U校园新版可能部分失效(社区反馈),宁慢勿快——
周期默认 20s 与真实客户端一致,时长按真实学习时长走,绝不瞬间拉满。
"""
from __future__ import annotations

import json
import ssl
import time

import websocket


def build_ws_url(uuid: str, token: str) -> str:
    return f"wss://ucontent.unipus.cn/unipusio/?uuid={uuid}&token={token}&EIO=3&transport=websocket"


def build_heartbeat_mes(uuid: str, token: str, tutorial_id: str,
                        tag1: str, tag2: str, idx: int = 0) -> tuple[str, str]:
    """构造鉴权帧与心跳帧。tag1=u1(单元), tag2=u1g2(节);URL 按 PC 播放器路径拼。"""
    auth = f"40/userActivities?uuid={uuid}&token={token},"
    data = ["start", {
        "module": tag2,
        "moduleGroup": tutorial_id,
        "client": "U校园pc",
        "url": (f"https://ucontent.unipus.cn/_pc_default/pc.html?cid=&appid="
                f"#/{tutorial_id}/courseware/{tag1}/{tag1}g1/{tag2}/__main"),
        "tag1": tag1,
        "tag2": tag2,
    }]
    mes = f"42/userActivities,{idx}" + json.dumps(data, ensure_ascii=False)
    return auth, mes


def heartbeat_loop(uuid: str, token: str, tutorial_id: str, tag1: str, tag2: str,
                   duration_s: int, period: float = 20.0,
                   on_log=None, stop_check=None) -> bool:
    """对指定节发心跳 duration_s 秒(真实节奏:period 间隔,总时长=真实学习时长)。
    返回 True=连接全程正常;False=中途断开/异常。stop_check() 返回 True 时提前结束。"""
    ws = websocket.WebSocket(sslopt={"cert_reqs": ssl.CERT_NONE})
    try:
        ws.connect(build_ws_url(uuid, token), timeout=15)
        auth, mes0 = build_heartbeat_mes(uuid, token, tutorial_id, tag1, tag2, 0)
        ws.send(auth)
        ws.settimeout(10)
        try:
            ws.recv()
        except Exception:
            pass
        log = on_log or (lambda m: print(f"    [ws] {m}"))
        log(f"心跳连接建立,目标 {duration_s}s / 周期 {period:.0f}s")
        end = time.time() + duration_s
        idx, sent = 0, 0
        while time.time() < end:
            if stop_check and stop_check():
                log("收到停止信号,提前结束。")
                break
            _, mes = build_heartbeat_mes(uuid, token, tutorial_id, tag1, tag2, idx)
            try:
                ws.send(mes)
                sent += 1
                ws.settimeout(5)
                try:
                    ws.recv()
                except Exception:
                    pass
            except Exception as e:
                log(f"发送失败: {e}")
                return False
            idx += 1
            time.sleep(min(period, max(1.0, end - time.time())))
        log(f"心跳完成:共 {sent} 帧")
        return True
    except Exception as e:
        print(f"    [ws!] 连接/鉴权失败: {e}")
        return False
    finally:
        try:
            ws.close()
        except Exception:
            pass
