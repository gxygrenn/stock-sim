# -*- coding: utf-8 -*-
"""参数护栏测试（_param_guard.py）：下一开盘成交 / 跌停顺延 / holdout 判定 / 计划哈希。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _param_guard as G

_p = _f = 0


def chk(name, cond, extra=""):
    global _p, _f
    if cond:
        _p += 1
        print("  PASS  %s" % name)
    else:
        _f += 1
        print("  FAIL  %s %s" % (name, extra))


CFG = {"stopLossPct": -6, "takeProfitPct": 8, "takeProfitSellFrac": 1.0,
       "trailPct": 5, "trailArmPct": 4}

# 1) episodes_of：单笔建仓保留，中途加仓剔除
trades = [
    {"time": "2026-01-02 10:00:00", "side": "买入", "code": "usAAA", "price": 100, "qty": 10, "name": "A"},
    {"time": "2026-01-03 10:00:00", "side": "卖出", "code": "usAAA", "price": 110, "qty": 10, "name": "A"},
    {"time": "2026-01-04 10:00:00", "side": "买入", "code": "usBBB", "price": 50, "qty": 10, "name": "B"},
    {"time": "2026-01-05 10:00:00", "side": "买入", "code": "usBBB", "price": 40, "qty": 10, "name": "B"},
    {"time": "2026-01-06 10:00:00", "side": "卖出", "code": "usBBB", "price": 60, "qty": 20, "name": "B"},
]
eps = G.episodes_of(trades, "us")
chk("episodes 只保留无加仓的单笔建仓", len(eps) == 1 and eps[0]["code"] == "usaaa" and eps[0]["shares"] == 10)

# 2) 下一开盘成交：收盘 +8% 触发止盈，成交价应取次日开盘 110 而不是触发日收盘 108
ep = {"account": "us", "code": "usT1", "name": "T", "entryDate": "2026-01-01", "entryPrice": 100.0, "shares": 10}
bars = [("2026-01-02", 100, 108, 109, 99, 1000),
        ("2026-01-05", 110, 111, 112, 109, 1000),
        ("2026-01-06", 112, 112, 113, 111, 1000)]
r = G.simulate(ep, bars, CFG)
chk("止盈在次日开盘成交（非当日收盘）", r and r["exitDate"] == "2026-01-05" and r["reason"] == "takeProfit" and r["ret"] > 9.5,
    str(r))

# 3) A股跌停开盘不能卖：顺延到下一可卖日
ep_cn = {"account": "cn_conservative", "code": "sh600000", "name": "P", "entryDate": "2026-01-01",
         "entryPrice": 10.0, "shares": 1000}
bars_cn = [("2026-01-02", 10.0, 10.0, 10.1, 9.9, 100000),
           ("2026-01-05", 10.0, 9.0, 10.0, 9.0, 100000),
           ("2026-01-06", 8.1, 8.4, 8.5, 8.1, 100000),
           ("2026-01-07", 8.6, 8.6, 8.7, 8.5, 100000),
           ("2026-01-08", 8.6, 8.6, 8.7, 8.5, 100000)]
rc = G.simulate(ep_cn, bars_cn, CFG)
chk("跌停开盘顺延，次日 8.6 卖出", rc and rc["exitDate"] == "2026-01-07" and rc["reason"] == "stop"
    and -17 < rc["ret"] < -12, str(rc))
chk("limit_pct 分板块", G.limit_pct("sz300750") == 20 and G.limit_pct("sh600000") == 10
    and G.limit_pct("usAAPL") is None)

# 4) holdout 判定：12 笔单笔建仓，提案放松止盈应过；收紧止损应挂
def mk_bars(code, n=45, start_px=100.0, step=1.02):
    out, px = [], start_px
    for i in range(n):
        d = "2026-%02d-%02d" % (2 + i // 28, 1 + i % 28)
        c = px * 1.02
        out.append((d, px, c, c * 1.01, px * 0.99, 100000))
        px = c
    return out

codes = ["usaa%02d" % i for i in range(12)]
trades2 = []
for i, c in enumerate(codes):
    trades2.append({"time": "2026-01-03 10:00:00", "side": "买入", "code": c, "price": 100.0, "qty": 10, "name": c})
    trades2.append({"time": "2026-03-20 10:00:00", "side": "卖出", "code": c, "price": 150.0, "qty": 10, "name": c})
st = {"us": {"config": dict(CFG), "trades": trades2}}
kl = {c: mk_bars(c) for c in codes}
rep = G.evaluate({"us": {"takeProfitPct": 30}}, states=st, klines=lambda c, n: kl.get(c, []), accounts=["us"])
chk("放松止盈：holdout 三段均改善 → pass", rep["verdict"] == "pass" and rep["trainMeanDelta"] > 0
    and rep["holdoutMeanDelta"] > 0 and rep["stressHoldoutMeanDelta"] > 0,
    "%s %s" % (rep.get("verdict"), G.brief(rep)))
chk("holdout 样本数与切分", rep["trainN"] == 9 and rep["holdoutN"] == 3, "train=%s hold=%s" % (rep["trainN"], rep["holdoutN"]))

rep2 = G.evaluate({"us": {"takeProfitPct": 3}}, states=st, klines=lambda c, n: kl.get(c, []), accounts=["us"])
chk("止盈收得太早：留出段变差 → fail", rep2["verdict"] == "fail" and rep2["holdoutMeanDelta"] < 0,
    G.brief(rep2))

rep3 = G.evaluate({"us": {"takeProfitPct": 30}}, states={"us": {"config": dict(CFG), "trades": trades2[:4]}},
                  klines=lambda c, n: kl.get(c, []), accounts=["us"])
chk("留出样本 <3 → insufficient", rep3["verdict"] == "insufficient", G.brief(rep3))

# 5) 计划哈希稳定且随参数变化
sha1 = G._plan_sha(["us"], {"us": {"takeProfitPct": 30, "stopLossPct": -6}})
sha2 = G._plan_sha(["us"], {"us": {"stopLossPct": -6, "takeProfitPct": 30}})
sha3 = G._plan_sha(["us"], {"us": {"takeProfitPct": 20, "stopLossPct": -6}})
chk("planSha 与键序无关、随参数变化", sha1 == sha2 and sha1 != sha3 and len(sha1) == 64)

print("\n_param_guard: %d passed, %d failed" % (_p, _f))
sys.exit(1 if _f else 0)
