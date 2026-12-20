# -*- coding: utf-8 -*-
"""投资论点账本测试（_thesis.py）：建账 / 幂等 / 只用复核日之前收盘 / 基准缺失 / 结案。"""
import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _thesis as T

_p = _f = 0


def chk(name, cond, extra=""):
    global _p, _f
    if cond:
        _p += 1
        print("  PASS  %s" % name)
    else:
        _f += 1
        print("  FAIL  %s %s" % (name, extra))


def mk_state(holding_shares=1000):
    return {
        "config": {"stopLossPct": -6},
        "holdings": ([{"code": "sh600000", "name": "浦发", "shares": holding_shares,
                       "cost": 10.5, "price": 11.0}] if holding_shares > 0 else []),
        "trades": [
            {"time": "2026-01-02 10:00:00", "side": "买入", "code": "sh600000", "price": 9.0, "qty": 500, "amount": 4500},
            {"time": "2026-01-03 10:00:00", "side": "卖出", "code": "sh600000", "price": 9.5, "qty": 500, "amount": 4750},
            {"time": "2026-01-05 10:00:00", "side": "买入", "code": "sh600000", "price": 10.4, "qty": 1000, "amount": 10400},
            {"time": "2026-01-06 10:00:00", "side": "买入", "code": "sh600000", "price": 10.7, "qty": 200, "amount": 2140},
        ],
        "reviewLog": [
            {"code": "sh600000", "verdict": "HOLD", "note": "旧的HOLD", "reviewedAt": "2026-01-04 09:00:00"},
            {"code": "sh600000", "verdict": "BUY", "note": "多头排列+相对强度高，买【R1命中:多头排列+相对强度高】",
             "reviewedAt": "2026-01-05 10:05:00"},
        ],
    }


ledger = {"theses": {}}
st = {"cn_conservative": mk_state(), "us": None, "cn_aggressive": {"config": {}, "holdings": [], "trades": []}}
r = T.sync(ledger, st, today=datetime.date(2026, 1, 10))
chk("首轮 sync 新建 1 条", r["created"] == 1 and len(ledger["theses"]) == 1, str(r))
t = ledger["theses"]["cn_conservative|sh600000"]
chk("入场日为当前持仓段首笔买入（非上一段）", t["entryDate"] == "2026-01-05", t["entryDate"])
chk("入场价取成本价", abs(t["entryPrice"] - 10.5) < 1e-6, str(t["entryPrice"]))
chk("逻辑取最新 BUY 评审 note", "多头排列" in t["logic"] and "旧的HOLD" not in t["logic"], t["logic"])
chk("三个复核日 +7/+28/+84", [c["due"] for c in t["checkpoints"]] == ["2026-01-12", "2026-02-02", "2026-03-30"],
    str([c["due"] for c in t["checkpoints"]]))

r2 = T.sync(ledger, st, today=datetime.date(2026, 1, 11))
chk("重复 sync 幂等（不新建不覆盖）", r2["created"] == 0 and ledger["theses"]["cn_conservative|sh600000"]["entryDate"] == "2026-01-05", str(r2))

# ---- 到期复核：只用 due 之前（含）的收盘 ----
def mk_kl_stock(future_px=20.0):
    bars = [
        ("2026-01-05", 10.3, 10.45, 10.5, 10.3, 1000),
        ("2026-01-08", 10.8, 11.0, 11.1, 10.6, 1000),        # 低 10.6 > 9.87
        ("2026-01-12", 11.0, 11.2, 11.3, 11.0, 1000),
        ("2026-01-20", 11.5, 12.0, 12.1, 11.4, 1000),
        ("2026-02-02", 12.0, 12.6, 12.7, 12.0, 1000),
        ("2026-02-10", 15.0, 16.0, 16.0, 15.0, 1000),
        ("2026-03-30", 19.0, future_px, future_px, 19.0, 1000),
    ]
    return bars


def mk_kl_bench():
    return [("2026-01-05", 3000, 3000, 3010, 2990, 1),
            ("2026-01-12", 3015, 3015, 3020, 3000, 1),
            ("2026-02-02", 3045, 3045, 3050, 3040, 1),
            ("2026-03-30", 3180, 3180, 3200, 3170, 1)]


kl_a = {"sh600000": mk_kl_stock(20.0), "sh000001": mk_kl_bench()}
done = T.review_due(ledger, today=datetime.date(2026, 2, 5),
                    klines=lambda c, n: kl_a.get(c, []))
rev = ledger["theses"]["cn_conservative|sh600000"]["reviews"]
chk("1-12 与 2-02 两期到期，3-30 未到期", set(rev.keys()) == {"7", "28"}, str(list(rev.keys())))
# 1-12：个股 11.2/10.5-1 = +6.667%；基准 3015/3000-1 = +0.5%；超额 ≈ +6.167
r7 = rev["7"]
chk("复核 1 只用 due 当日收盘（11.2，不是未来 16/20）", r7["asOfClose"] == "2026-01-12"
    and abs(r7["retPct"] - (11.2 / 10.5 - 1) * 100) < 0.01, str(r7))
chk("相对基准超额与 hit 判定", abs(r7["excessPct"] - (r7["retPct"] - r7["benchRetPct"])) < 0.01
    and r7["result"] == "hit", str(r7))
# 改变未来行情不应改变已到期复核结果
kl_b = {"sh600000": mk_kl_stock(99.0), "sh000001": mk_kl_bench()}
led2 = {"theses": {}}
T.sync(led2, st, today=datetime.date(2026, 1, 10))
T.review_due(led2, today=datetime.date(2026, 2, 5), klines=lambda c, n: kl_b.get(c, []))
rev2 = led2["theses"]["cn_conservative|sh600000"]["reviews"]
chk("未来行情不影响复核结果（无前视）", rev2["7"]["retPct"] == r7["retPct"] and rev2["28"]["retPct"] == rev["28"]["retPct"])
chk("touchedStop 期间最低 10.6 未破 9.87 → False", rev["7"]["touchedStop"] is False, str(rev["7"]))

# 基准缺失 → partial/unable，但不阻断
led3 = {"theses": {}}
T.sync(led3, st, today=datetime.date(2026, 1, 10))
T.review_due(led3, today=datetime.date(2026, 1, 20), klines=lambda c, n: mk_kl_stock() if c == "sh600000" else [])
rv = led3["theses"]["cn_conservative|sh600000"]["reviews"]["7"]
chk("基准取不到：仍有收益、结果记 unable", rv["status"] == "partial" and rv["result"] == "unable"
    and rv["retPct"] is not None and rv["excessPct"] is None, str(rv))

# 无 bar 到 due → unable
led4 = {"theses": {}}
T.sync(led4, st, today=datetime.date(2026, 1, 10))
T.review_due(led4, today=datetime.date(2026, 1, 20), klines=lambda c, n: [])
rv = led4["theses"]["cn_conservative|sh600000"]["reviews"]["7"]
chk("取不到行情记 unable", rv["status"] == "unable" and rv["reason"] == "no_bar_before_due", str(rv))

# 结案
st_closed = {"cn_conservative": mk_state(0), "us": {"config": {}, "holdings": [], "trades": []},
             "cn_aggressive": {"config": {}, "holdings": [], "trades": []}}
r3 = T.sync(ledger, st_closed, today=datetime.date(2026, 2, 10))
chk("持仓清空 → 结案", r3["closed"] == 1 and ledger["theses"]["cn_conservative|sh600000"]["status"] == "closed",
    str(r3))

# 触及止损线标记
led5 = {"theses": {}}
T.sync(led5, st, today=datetime.date(2026, 1, 10))
kl_stop = {"sh600000": [("2026-01-05", 10.3, 10.45, 10.5, 10.3, 1000),
                        ("2026-01-09", 10.0, 9.5, 10.0, 9.5, 1000),
                        ("2026-01-12", 11.0, 11.2, 11.3, 11.0, 1000)],
           "sh000001": mk_kl_bench()}
T.review_due(led5, today=datetime.date(2026, 1, 20), klines=lambda c, n: kl_stop.get(c, []))
chk("期间最低 9.5 ≤ 成本 10.5×0.94 → touchedStop True",
    led5["theses"]["cn_conservative|sh600000"]["reviews"]["7"]["touchedStop"] is True)

print("\nthesis: %d passed, %d failed" % (_p, _f))
sys.exit(1 if _f else 0)
