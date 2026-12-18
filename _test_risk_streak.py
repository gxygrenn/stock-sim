# -*- coding: utf-8 -*-
"""_risk.circuit_breaker 连亏口径回归（2026-12-18）：
只统计「全仓离场且亏损≥1%」的终局事件；部分减仓 / <1% 微亏不计连亏、不重置冷却起点。
运行: NO_PROXY="*" python _test_risk_streak.py
"""
import datetime
import _risk as RK

NOW = datetime.datetime(2026, 12, 18, 15, 0)


def mk(trades, holdings=None):
    return {"cash": 50000.0, "holdings": holdings or [], "trades": trades}


def sell(code, qty, pnl, pct, tm):
    return {"time": tm, "side": "卖出", "code": code, "name": code, "qty": qty,
            "price": 10.0, "amount": qty * 10.0, "pnl": pnl, "pnlPct": pct, "reason": "t"}


def cb(s):
    return RK.circuit_breaker(s, as_of=NOW)


def rules(r):
    return [x["rule"] for x in r["triggered_rules"]]


# 1) 部分减仓亏损（卖后仍持股）不计连亏
s = mk([sell("shA", 50, -200, -2.0, "2026-12-17 10:00:00"),
        sell("shA", 50, -200, -2.0, "2026-12-18 10:00:00")],
       holdings=[{"code": "shA", "shares": 100, "price": 10.0}])
r = cb(s)
assert r["metrics"]["consecutive_losses"] == 0, r["metrics"]
assert "losing_streak_cooldown" not in rules(r), rules(r)

# 2) 全仓离场但微亏（<1%，如移动止盈近乎打平）不计连亏
s = mk([sell("shB", 100, -20, -0.3, "2026-12-17 10:00:00"),
        sell("shC", 100, -15, -0.2, "2026-12-18 10:00:00")])
r = cb(s)
assert r["metrics"]["consecutive_losses"] == 0, r["metrics"]
assert "losing_streak_cooldown" not in rules(r), rules(r)

# 3) 两笔全仓且亏损≥1% 的终局事件 → 连亏 2 笔触发冷却，起点取最近一笔
s = mk([sell("shD", 100, -600, -6.0, "2026-12-17 10:00:00"),
        sell("shE", 100, -400, -4.0, "2026-12-18 09:45:00")])
r = cb(s)
assert r["metrics"]["consecutive_losses"] == 2, r["metrics"]
assert r["recommendation"] == "COOLDOWN", r["recommendation"]
st = [x for x in r["triggered_rules"] if x["rule"] == "losing_streak_cooldown"][0]
assert st["active_until"] == "2026-12-19T09:45:00", st

# 4) 夹在中间的部分减仓/微亏既不计数也不重置起点（起点仍是 12-17 10:00）
s = mk([sell("shF", 100, -600, -6.0, "2026-12-17 10:00:00"),
        sell("shG", 50, -100, -2.0, "2026-12-17 14:00:00"),
        sell("shH", 100, -10, -0.1, "2026-12-18 10:00:00")],
       holdings=[{"code": "shG", "shares": 50, "price": 10.0}])
r = cb(s)
assert r["metrics"]["consecutive_losses"] == 1, r["metrics"]
assert "losing_streak_cooldown" not in rules(r), rules(r)

# 5) 盈利终局事件仍打断连亏；缺失 pnl 仍 fail-closed
s = mk([sell("shI", 100, -600, -6.0, "2026-12-17 10:00:00"),
        sell("shJ", 100, 300, 3.0, "2026-12-18 10:00:00"),
        sell("shK", 100, -500, -5.0, "2026-12-18 11:00:00")])
assert cb(s)["metrics"]["consecutive_losses"] == 1, cb(s)["metrics"]
s = mk([{"time": "2026-12-18 10:00:00", "side": "卖出", "code": "shX", "qty": 100,
         "price": 10.0, "amount": 1000.0}])
r = cb(s)
assert r["data_quality"] == "PARTIAL" and r["recommendation"] == "HALTED", r
# 6) 熔断截止落在收盘前 30 分钟内 → 提前到 14:30（A股）/ 04:30（美股冬令时）
s = mk([sell("shL", 100, -600, -6.0, "2026-12-17 10:00:00"),
        sell("shM", 100, -400, -4.0, "2026-12-17 14:44:49")])
s["account"] = "cn_conservative"
st = [x for x in cb(s)["triggered_rules"] if x["rule"] == "losing_streak_cooldown"][0]
assert st["active_until"] == "2026-12-18T14:30:00", st
s["trades"][1]["time"] = "2026-12-17 14:00:00"
st = [x for x in cb(s)["triggered_rules"] if x["rule"] == "losing_streak_cooldown"][0]
assert st["active_until"] == "2026-12-18T14:00:00", st
s = mk([sell("usX", 10, -600, -6.0, "2026-12-17 22:00:00"),
        sell("usY", 10, -400, -4.0, "2026-12-18 04:45:00")])
s["account"] = "us"
st = [x for x in cb(s)["triggered_rules"] if x["rule"] == "losing_streak_cooldown"][0]
assert st["active_until"] == "2026-12-19T04:30:00", st
print("OK 7/7")
