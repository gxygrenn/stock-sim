#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""盘中引擎入口闸门：只判断现在 A 股或美股是否处于可交易/预热时段。

输出一行：
  OPEN    —— 至少一个市场在时段内（美股含开盘前 15 分钟预热），随后按 _intraday_prompt.md 全文执行
  CLOSED  —— 两个市场都休市，调用方只需做收盘结算保底后回一句休市跳过

北京时间固定 UTC+8；美东按夏令时规则换算（3 月第二个周日 ~ 11 月第一个周日为 UTC-4，其余 UTC-5，
与 multi-market/sim_time.us_dst 一致，不依赖 Windows 缺失的 tzdata）。
shortcut: 不识别法定节假日（A 股节假日 / 美股假日），节假日会按 OPEN 放行交给原流程自判；
          升级时机：节假日空跑再次成为主要噪音时，接入 sim_account.CN_HOLIDAYS 与美股假日历。
"""
import sys
from datetime import datetime, timedelta, time as dtime, timezone


def _us_dst(d):
    """3 月第二个周日 ~ 11 月第一个周日为美国夏令时（按美东当地日期判断）。"""
    mar1 = datetime(d.year, 3, 1)
    second_sun_mar = mar1 + timedelta(days=(6 - mar1.weekday()) % 7 + 7)
    nov1 = datetime(d.year, 11, 1)
    first_sun_nov = nov1 + timedelta(days=(6 - nov1.weekday()) % 7)
    return second_sun_mar <= d < first_sun_nov


def is_market_open(now_utc):
    """now_utc: naive datetime in UTC."""
    bj = now_utc + timedelta(hours=8)
    if bj.weekday() < 5:
        t = bj.time()
        if dtime(9, 30) <= t <= dtime(11, 30) or dtime(13, 0) <= t <= dtime(15, 0):
            return True
    std = now_utc - timedelta(hours=5)
    ny = std if not _us_dst(std) else now_utc - timedelta(hours=4)
    if ny.weekday() < 5:
        t = ny.time()
        if dtime(9, 15) <= t <= dtime(16, 0):
            return True
    return False


def _self_test():
    def utc(y, mo, d, hh, mm):
        # 入参为北京时间，换算成 UTC
        return datetime(y, mo, d, hh, mm) - timedelta(hours=8)

    cases = [
        ((2026, 12, 28, 10, 20), True, "A股周一上午盘"),
        ((2026, 12, 28, 11, 20), True, "A股上午收盘前"),
        ((2026, 12, 28, 12, 20), False, "A股午休、美股未开"),
        ((2026, 12, 28, 13, 20), True, "A股下午盘"),
        ((2026, 12, 28, 15, 20), False, "A股已收盘、美股未开"),
        ((2026, 12, 28, 17, 15), False, "晚间空档"),
        ((2026, 12, 28, 21, 20), False, "冬令时 21:20 美股未到预热"),
        ((2026, 12, 28, 22, 20), True, "冬令时 22:20 美股预热"),
        ((2026, 12, 29, 4, 20), True, "冬令时美股尾盘(周二凌晨)"),
        ((2026, 12, 29, 5, 20), False, "冬令时美股已收盘"),
        ((2026, 7, 15, 21, 20), True, "夏令时 21:20 美股预热"),
        ((2026, 7, 16, 3, 20), True, "夏令时美股尾盘"),
        ((2026, 7, 16, 4, 20), False, "夏令时美股已收盘"),
        ((2026, 12, 26, 0, 20), True, "周六凌晨=美股周五盘中"),
        ((2026, 12, 27, 0, 20), False, "周日凌晨=美股周六休市"),
        ((2026, 12, 27, 10, 20), False, "周日全天休市"),
    ]
    for (y, mo, d, hh, mm), want, label in cases:
        got = is_market_open(utc(y, mo, d, hh, mm))
        assert got == want, "%s: got %s want %s" % (label, got, want)
    print("self-test ok (%d cases)" % len(cases))


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        _self_test()
    else:
        print("OPEN" if is_market_open(datetime.now(timezone.utc).replace(tzinfo=None)) else "CLOSED")
