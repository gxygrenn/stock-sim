# -*- coding: utf-8 -*-
"""交易时段与时间工具：A股/美股开市判定、批单时效、价格缓存。"""

import json
import os
import re
import sys
import threading
import time
import urllib.request
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import server  # noqa: E402



def age_hours(ts):
    """时间戳距今多少小时；无法解析返回 -1。"""
    try:
        return (datetime.now() - datetime.strptime(ts, "%Y-%m-%d %H:%M:%S")).total_seconds() / 3600.0
    except Exception:
        return -1.0



def us_dst(now=None):
    """美国夏令时（DST）判断：3月第二个周日 02:00 开始，11月第一个周日 02:00 结束。"""
    d = now or datetime.now()
    # 3月第二个周日
    mar1 = datetime(d.year, 3, 1)
    second_sun_mar = mar1 + timedelta(days=(6 - mar1.weekday()) % 7 + 7)
    # 11月第一个周日
    nov1 = datetime(d.year, 11, 1)
    first_sun_nov = nov1 + timedelta(days=(6 - nov1.weekday()) % 7)
    return second_sun_mar <= d < first_sun_nov



def cn_trading(now):
    """A 股连续竞价时段（工作日 09:30-11:30 / 13:00-15:00），法定节假日休市。"""
    if now.weekday() >= 5 or is_cn_holiday(now):
        return False
    hm = now.hour * 60 + now.minute
    return (570 <= hm <= 690) or (780 <= hm <= 900)



def cn_close_sweep_window(now):
    """A 股收盘前补扫窗口：工作日 14:40-14:59（法定节假日休市）。

    背景（2026-11-24）：check_stops 只在每小时 :40 的扫描时刻取价，14:40 到 15:00
    收盘之间是 20 分钟盲区。建设银行 11-20 收盘 +8.75%、盘中最高 +8.92%，越过 8%
    止盈线却一股未卖（tpDate 为空），11-23 盘中再到 +8.41% 同样漏掉，两日回吐约 374 元。
    这不是阈值问题，是「根本没机会触发」。补扫只做纯代码判定，不取新闻、不算信号。

    窗口从 14:40 起而不是 14:55：补扫靠「有访问就触发」，云端沙箱无人访问时后台线程
    会被挂起（11-24 实测 worker 80 分钟没推进扫描）。14:40 那轮盘中自动化通常只跑 2~5
    分钟，窗口若从 14:50 起就会整段错过它的访问；从 14:40 起则必然被覆盖，窗口内 3 分钟
    节流还能在后续访问中重复检查到收盘。补扫只判 stop/止盈，早查不会造成「提前卖」——
    B 档全清本来就是任何时刻触线即卖。
    """
    if now.weekday() >= 5 or is_cn_holiday(now):
        return False
    hm = now.hour * 60 + now.minute
    return 14 * 60 + 40 <= hm < 15 * 60



def _us_win_hm(now):
    """美股可成交窗口的北京时间边界（分钟数）：返回 (开盘, 收盘)。

    口径 = 美东 04:00-20:00 的日间三段（盘前 + 常规 + 盘后），
    换算北京：夏令时 16:00-次日 08:00 / 冬令时 17:00-次日 09:00。

    2026-12-10 决策：市场已于 2026-12-06（美东）进入 23×5——美东 21:00 至次日
    20:00 连续交易、仅休 20:00-21:00（北京每日 09:00-10:00 冬令时）。
    隔夜段（北京 10:00-17:00）虽真实可交易，但流动性稀薄、买卖价差宽，
    按最新价无条件成交会把模拟盘的价格基准弄脏，故**不纳入成交**，只保留日间段。
    """
    if us_dst(now):
        return 16 * 60, 8 * 60      # 16:00 - 次日 08:00
    return 17 * 60, 9 * 60          # 17:00 - 次日 09:00


def us_trading(now):
    """美股可成交窗口（按北京时间换算）：美东 04:00-20:00，含盘前/常规/盘后。

    夏令时 16:00-次日 08:00 / 冬令时 17:00-次日 09:00；交易周为北京周一开盘
    至周六收盘（冬令时周一 17:00 → 周六 09:00）。隔夜段（美东 21:00-04:00）
    不纳入，见 _us_win_hm 的说明。
    """
    wd = now.weekday()                  # 0=周一 … 4=周五, 5=周六, 6=周日
    hm = now.hour * 60 + now.minute
    ope, close_hm = _us_win_hm(now)
    if wd <= 4 and hm >= ope:           # 周一~周五：当日开盘后
        return True
    if 1 <= wd <= 5 and hm < close_hm:  # 周二~周六：前一日开盘延续至凌晨收盘
        return True
    return False



def _next_session_open(dt, market=None):
    """dt 之后（含）的第一个可成交时刻；dt 本身在盘中则原样返回。

    美股口径与 us_trading() 同一把尺子（2026-12-10 起：北京 17:00-次日 09:00
    冬令时 / 16:00-次日 08:00 夏令时），不再以常规时段 21:30/22:30 为开盘。
    """
    market = market or ((ACCOUNTS.get(server.current_account()) or {}).get("market") or "cn")
    cur = dt
    for _ in range(20):
        if market == "us":
            if us_trading(cur):
                return cur
            # 不在盘中：顺延到「当日窗口开盘」，已过则顺延到次日
            ope, _close = _us_win_hm(cur)
            cand = cur.replace(hour=ope // 60, minute=0, second=0, microsecond=0)
            if cand <= cur:
                cand = (cur + timedelta(days=1)).replace(
                    hour=ope // 60, minute=0, second=0, microsecond=0)
            cur = cand
            continue
        if cur.weekday() < 5 and not is_cn_holiday(cur):
            hm = cur.hour * 60 + cur.minute
            if 570 <= hm < 690 or 780 <= hm < 900:
                return cur
            if hm < 570:
                return cur.replace(hour=9, minute=30, second=0, microsecond=0)
            if hm < 780:
                return cur.replace(hour=13, minute=0, second=0, microsecond=0)
        cur = (cur + timedelta(days=1)).replace(
            hour=9, minute=30, second=0, microsecond=0)
    return dt



def approved_age_hours(ts, market=None):
    """已批准结论的「有效年龄」：从 max(评审时刻, 下一个交易时段开盘) 起算。

    2026-10-28 修正：周末/深夜批出来的单，计时起点顺延到下一个交易时段开盘，
    避免在根本没有成交机会的时段里空转过期（T15：10-26 三账户各废 5 条，
    15 条判断零成本沉没）。盘中批的单仍按原 8h/12h 计时，隔夜陈旧结论照样作废
    ——「A股只当日成交、隔夜一律重评」的防线不变。时间戳解析失败退回墙钟口径。
    """
    market = market or ((ACCOUNTS.get(server.current_account()) or {}).get("market") or "cn")
    try:
        ref = datetime.strptime(ts, "%Y-%m-%d %H:%M:%S")
    except Exception:
        return age_hours(ts)
    start = _next_session_open(ref, market)
    return (datetime.now() - start).total_seconds() / 3600.0



def cached_price(s, code):
    """取上一次刷新缓存下来的现价（不发网络请求），用于入队时留档信号价。"""
    q = (s.get("poolQuote") or {}).get(code) or {}
    try:
        return float(q.get("price") or 0)
    except Exception:
        return 0.0
