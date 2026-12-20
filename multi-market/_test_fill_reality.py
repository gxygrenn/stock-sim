# -*- coding: utf-8 -*-
"""撮合真实性审计测试（_fill_reality.py，2026-12-20）。"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import _fill_reality as F

_p = _f = 0


def chk(name, cond, extra=""):
    global _p, _f
    if cond:
        _p += 1
        print("  PASS  %s" % name)
    else:
        _f += 1
        print("  FAIL  %s %s" % (name, extra))


chk("主板 10%、创业板/科创板 20%", F.limit_pct("sh600000") == 10.0
    and F.limit_pct("sz000001") == 10.0 and F.limit_pct("sz300750") == 20.0
    and F.limit_pct("sh688169") == 20.0)

BARS = [
    ("2026-12-01", 10.0, 10.0, 10.2, 9.8, 1000),
    ("2026-12-02", 10.0, 10.5, 10.6, 10.0, 1000),   # 前收 10.0，带 [9.0, 11.0]
    ("2026-12-03", 10.5, 10.6, 10.7, 10.4, 1000),   # 前收 10.5，带 [9.45, 11.55]
]


def tr(time, side, qty, price, code="sh600000"):
    return {"time": time, "side": side, "code": code, "name": "甲", "qty": qty, "price": price}


TRADES = [
    tr("2026-12-01 10:00", "买入", 200, 10.0),          # 正常整手
    tr("2026-12-02 09:40", "买入", 150, 10.5),          # lot_size
    tr("2026-12-02 10:00", "卖出", 100, 10.5),          # 当日买当日卖：昨收 200 可用 200 → 合规
    tr("2026-12-03 09:40", "卖出", 300, 10.6),          # 昨收持股 250（200+150-100）→ 超卖 50 → t_plus_1
    tr("2026-12-03 10:00", "买入", 100, 12.0),          # 超 +11.55 → limit_band
    tr("2026-12-03 10:10", "买入", 100, 10.68),         # 高于当日 high 10.7*1.002=10.72? 10.68 在区间内
    tr("2026-12-03 10:20", "买入", 100, 11.5),          # 区间外(10.7)但在价格带内 → warn price_out
    tr("2026-12-04 10:00", "买入", 100, 10.6),          # 无日K → suspended
]
res = F.audit_account("cn_conservative", {"trades": TRADES}, klines=lambda code: BARS)
sm = res["summary"]
vk = sm["byKind"]
chk("lot_size 1（仅 150 股买入）", vk.get("lot_size") == 1, vk)
chk("t_plus_1 1（超卖 50 股）", vk.get("t_plus_1") == 1, vk)
chk("limit_band 1（12.0 > 11.55）", vk.get("limit_band") == 1, vk)
chk("suspended 1（12-04 无日K）", vk.get("suspended") == 1, vk)
chk("price_out 2（12.0 与 11.5 均在当日区间外）", sm["warnByKind"].get("price_out") == 2, sm)
chk("T+1 超卖细节写明数量", "超卖 50 股" in next(x["detail"] for x in res["violations"]
                                                if x["kind"] == "t_plus_1"))
tp = next(x for x in res["violations"] if x["kind"] == "t_plus_1")
chk("合规的 12-02 卖 100 未被误报", tp["time"].startswith("2026-12-03"))

# 美股：同日买卖合法、无涨跌停、1 股起
US_BARS = [("2026-12-01", 100, 100, 101, 99, 1000), ("2026-12-02", 100, 102, 103, 99, 1000)]
US_TRADES = [tr("2026-12-02 22:40", "买入", 7, 102.0, "usAAPL"),
             tr("2026-12-02 23:10", "卖出", 7, 102.5, "usAAPL"),
             tr("2026-12-10 22:40", "买入", 3, 130.0, "usAAPL")]
r2 = F.audit_account("us", {"trades": US_TRADES}, klines=lambda code: US_BARS)
chk("美股同日买卖不算 T+1、7 股不报整手（仅 12-10 无 bar 报 suspended）",
    r2["summary"]["byKind"] == {"suspended": 1}, r2["violations"])
chk("美股休市日无 bar 仍报 suspended", r2["summary"]["byKind"].get("suspended") == 1, r2["summary"])

rep = F.run({"us": {"trades": US_TRADES}, "cn_conservative": {"trades": TRADES},
             "cn_aggressive": None}, klines=lambda code: BARS if code == "sh600000" else US_BARS)
chk("缺 state 的账户记 error 不崩", rep["accounts"]["cn_aggressive"].get("error") == "state_unavailable")
lines = F.brief(rep, limit=2)
chk("brief 输出账户汇总行", any("cn_conservative" in x and "违规" in x for x in lines), lines)

print("合计 PASS %d / FAIL %d" % (_p, _f))
sys.exit(1 if _f else 0)
