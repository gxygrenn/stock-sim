# -*- coding: utf-8 -*-
"""美股可成交窗口（2026-12-10 起：盘前+常规+盘后，不含隔夜段）纯逻辑验证。

口径：美东 04:00-20:00 = 夏令时北京 16:00-次日08:00 / 冬令时北京 17:00-次日09:00。
隔夜段（美东 21:00-04:00，北京 10:00-17:00 冬令时）真实可交易但**不纳入成交**。
纯逻辑，不碰状态、不发网络请求。
"""
import sys
import datetime
sys.path.insert(0, '.')

import server

us_trading = server.us_trading
_next_session_open = server._next_session_open
_us_win_hm = server._us_win_hm

ok = fail = 0


def check(name, cond, detail=""):
    global ok, fail
    if cond:
        ok += 1
        print("PASS  %s" % name)
    else:
        fail += 1
        print("FAIL  %s  %s" % (name, detail))


def dt(y, m, d, hh, mm=0):
    return datetime.datetime(y, m, d, hh, mm)


# ============ 一、窗口边界（分钟数） ============
# 2026-11-01 为 11 月第一个周日 → 12-10 冬令时、07-15 夏令时
check("冬令时窗口 = 17:00-次日09:00",
      _us_win_hm(dt(2026, 12, 10, 12)) == (17 * 60, 9 * 60), _us_win_hm(dt(2026, 12, 10, 12)))
check("夏令时窗口 = 16:00-次日08:00",
      _us_win_hm(dt(2026, 7, 15, 12)) == (16 * 60, 8 * 60), _us_win_hm(dt(2026, 7, 15, 12)))

# ============ 二、冬令时（2026-12-10 周四 ~ 12-14 周一） ============
check("冬 周四16:59 未开盘", us_trading(dt(2026, 12, 10, 16, 59)) is False)
check("冬 周四17:00 盘前开盘", us_trading(dt(2026, 12, 10, 17)) is True)
check("冬 周四21:00 常规时段", us_trading(dt(2026, 12, 10, 21)) is True)
check("冬 周五08:59 盘后尾段", us_trading(dt(2026, 12, 11, 8, 59)) is True)
check("冬 周五09:00 已收盘", us_trading(dt(2026, 12, 11, 9)) is False)
check("冬 周五10:30 隔夜段不纳入", us_trading(dt(2026, 12, 11, 10, 30)) is False)
check("冬 周六03:00 属美股周五盘中", us_trading(dt(2026, 12, 12, 3)) is True)
check("冬 周六09:00 周线收盘", us_trading(dt(2026, 12, 12, 9)) is False)
check("冬 周日20:00 周末休市", us_trading(dt(2026, 12, 13, 20)) is False)
check("冬 周一03:00 属美股周日 休市", us_trading(dt(2026, 12, 14, 3)) is False)
check("冬 周一17:00 新交易周开盘", us_trading(dt(2026, 12, 14, 17)) is True)

# ============ 三、夏令时（2026-07-15 周三 / 07-16 周四） ============
check("夏 周三15:59 未开盘", us_trading(dt(2026, 7, 15, 15, 59)) is False)
check("夏 周三16:00 盘前开盘", us_trading(dt(2026, 7, 15, 16)) is True)
check("夏 周四07:59 盘后尾段", us_trading(dt(2026, 7, 16, 7, 59)) is True)
check("夏 周四08:00 已收盘", us_trading(dt(2026, 7, 16, 8)) is False)

# ============ 四、保质期起点顺延（与 us_trading 同一把尺子） ============
d = dt(2026, 12, 10, 10)          # 冬令时周四白天（休市段）
check("冬 周四10:00 -> 顺延到当日17:00",
      _next_session_open(d, 'us') == dt(2026, 12, 10, 17), _next_session_open(d, 'us'))

d = dt(2026, 12, 10, 20)          # 盘中
check("冬 周四20:00 盘中 -> 起点不变",
      _next_session_open(d, 'us') == d, _next_session_open(d, 'us'))

d = dt(2026, 12, 11, 4)           # 凌晨盘中（承接前一日）
check("冬 周五04:00 盘中 -> 起点不变",
      _next_session_open(d, 'us') == d, _next_session_open(d, 'us'))

d = dt(2026, 12, 12, 10)          # 周六白天（周线已收）
check("冬 周六10:00 -> 顺延到下周一17:00",
      _next_session_open(d, 'us') == dt(2026, 12, 14, 17), _next_session_open(d, 'us'))

d = dt(2026, 7, 15, 10)           # 夏令时周三白天
check("夏 周三10:00 -> 顺延到当日16:00",
      _next_session_open(d, 'us') == dt(2026, 7, 15, 16), _next_session_open(d, 'us'))

print("\n结果：%d 通过, %d 失败" % (ok, fail))
sys.exit(1 if fail else 0)
