# -*- coding: utf-8 -*-
"""影子对账测试（_shadow_reconcile.py）：账实恒等 / 评审-成交缺口 / 提交-落库一致性。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _shadow_reconcile as S

_p = _f = 0


def chk(name, cond, extra=""):
    global _p, _f
    if cond:
        _p += 1
        print("  PASS  %s" % name)
    else:
        _f += 1
        print("  FAIL  %s %s" % (name, extra))


# ---- 1) 会计恒等式 ----
st_buy = {
    "account": "cn_conservative", "initCapital": 10000.0, "cash": 4995.0, "realized": 0.0, "fees": 5.0,
    "trades": [{"time": "2026-12-01 10:00:00", "side": "买入", "code": "sh600000", "price": 50.0,
                "qty": 100, "amount": 5000.0, "fee": 5.0}],
    "holdings": [{"code": "sh600000", "shares": 100, "cost": 50.05, "price": 55.0}],
}
a = S.accounting(st_buy)
chk("买入后账实相符", a["ok"] and a["cashDiff"] == 0 and a["idDiff"] == 0, str(a))

st_sell = {
    "account": "cn_conservative", "initCapital": 10000.0, "cash": 10986.94, "realized": 986.94, "fees": 13.06,
    "trades": [
        {"time": "2026-12-01 10:00:00", "side": "买入", "code": "sh600000", "price": 50.0, "qty": 100,
         "amount": 5000.0, "fee": 5.0},
        {"time": "2026-12-02 10:00:00", "side": "卖出", "code": "sh600000", "price": 60.0, "qty": 100,
         "amount": 6000.0, "fee": 8.06}],
    "holdings": [{"code": "sh600000", "shares": 0, "cost": 0.0, "price": 60.0}],
}
a = S.accounting(st_sell)
chk("卖出清仓后账实相符（清仓残影不计市值）", a["ok"] and a["idDiff"] == 0 and a["holdings"] == 0, str(a))

st_bad = dict(st_buy, cash=4495.0)
a = S.accounting(st_bad)
chk("现金被吞 500 → 超差", (not a["ok"]) and abs(a["cashDiff"] - 500) < 0.01, str(a))

st_nofee = {
    "account": "us", "initCapital": 1000.0, "cash": 500.0, "realized": 0.0,
    "trades": [{"time": "2026-12-01 10:00:00", "side": "买入", "code": "usAAA", "price": 50.0, "qty": 10,
                "amount": 500.0}],
    "holdings": [{"code": "usAAA", "shares": 10, "cost": 50.0, "price": 60.0}],
}
a = S.accounting(st_nofee)
chk("旧成交缺 fee 字段按 0 计、仍能对平", a["ok"] and a["noFeeTrades"] == 1, str(a))

# ---- 2) 评审 → 成交缺口分类 ----
rl = [
    {"code": "sh600000", "name": "甲", "verdict": "HOLD", "reviewedAt": "2026-12-19 10:00:00",
     "outcome": "HOLD，出队", "queued": False},
    {"code": "sh600001", "name": "乙", "verdict": "BUY", "reviewedAt": "2026-12-19 10:01:00",
     "outcome": "已买入 100 股", "queued": True, "fillPrice": 10.0},
    {"code": "sh600002", "name": "丙", "verdict": "BUY", "reviewedAt": "2026-12-19 10:02:00",
     "outcome": "待成交", "queued": True, "fillPrice": None},
    {"code": "sh600003", "name": "丁", "verdict": "SELL", "reviewedAt": "2026-12-18 10:00:00",
     "outcome": "已卖出 100 股", "queued": True, "fillPrice": 9.0},
]
exp = [{"code": "sh600002", "name": "丙", "direction": "买入", "state": "rejected",
        "time": "2026-12-19 10:03:00", "why": "可下1917<minBuy2000"},
       {"code": "sh600002", "name": "丙", "direction": "买入", "state": "rejected",
        "time": "2026-12-18 10:03:00", "why": "窗口外"}]
g = S.review_gaps({"reviewLog": rl, "expiredReviews": exp}, since="2026-12-19", today="2026-12-19")
chk("窗口内 3 条：HOLD 1 / 成交 1 / 挂起 1", g["total"] == 3 and g["hold"] == 1 and g["filled"] == 1
    and len(g["stuck"]) == 1 and g["stuck"][0]["code"] == "sh600002", str(g))
chk("窗口外记录不计；被拒 1 条", len(g["rejected"]) == 1 and g["rejected"][0]["code"] == "sh600002", str(g["rejected"]))

# ---- 3) 提交 verdict vs 落库 verdict ----
rows = [
    {"time": "2026-12-19 10:00:00", "account": "us", "code": "usAAA", "verdict": "HOLD", "ok": True},
    {"time": "2026-12-19 11:00:00", "account": "us", "code": "usBBB", "verdict": "SELL", "ok": True},
    {"time": "2026-12-19 12:00:00", "account": "us", "code": "usCCC", "verdict": "BUY", "ok": True},
    {"time": "2026-12-19 12:30:00", "account": "us", "code": "usDDD", "verdict": "BUY", "ok": False},
]
landed = [
    {"code": "usAAA", "verdict": "HOLD", "reviewedAt": "2026-12-19 10:00:05"},
    {"code": "usBBB", "verdict": "HOLD", "reviewedAt": "2026-12-19 11:00:10"},
    {"code": "usBBB", "verdict": "SELL", "reviewedAt": "2026-12-19 11:30:00"},   # 取最早落库那条
]
sub = S.reconcile_submitted(rows, landed)
chk("提交一致 1 条", sub["matched"] == 1, str(sub))
chk("提交 SELL 落库 HOLD → 检出不一致", len(sub["mismatch"]) == 1 and sub["mismatch"][0]["code"] == "usbbb", str(sub))
chk("reviewLog 找不到 → missing；失败提交不参与", len(sub["missing"]) == 1 and sub["missing"][0]["code"] == "usccc", str(sub))

# ---- 4) run() 汇总 ----
minimal = {"initCapital": 1000.0, "cash": 1000.0, "realized": 0.0, "trades": [], "holdings": []}
states = {"us": minimal, "cn_conservative": st_buy, "cn_aggressive": minimal}
rep = S.run(states, days=1, today="2026-12-19", submitted_rows=[
    {"time": "2026-12-19 10:00:00", "account": "us", "code": "usAAA", "verdict": "HOLD", "ok": True}])
chk("run() 正常返回 ok（无提交留痕→不判 missing 因为无 reviewLog 时 missing 触发）",
    rep["accounts"]["cn_conservative"]["accounting"]["ok"] and not rep["accounts"]["cn_conservative"]["submitted"]["missing"])
chk("有待核提交但 reviewLog 无记录 → 标异常", rep["ok"] is False
    and len(rep["accounts"]["us"]["submitted"]["missing"]) == 1, str(rep["accounts"]["us"]["submitted"]))

print("\nshadow_reconcile: %d passed, %d failed" % (_p, _f))
sys.exit(1 if _f else 0)
