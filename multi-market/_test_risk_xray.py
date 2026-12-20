# -*- coding: utf-8 -*-
"""组合风险透视测试（_risk_xray.py，2026-12-20）。"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import _risk_xray as X

_p = _f = 0


def chk(name, cond, extra=""):
    global _p, _f
    if cond:
        _p += 1
        print("  PASS  %s" % name)
    else:
        _f += 1
        print("  FAIL  %s %s" % (name, extra))


def st(cash, holdings, history=None, pool=None):
    return {"cash": cash, "holdings": holdings, "history": history or [], "pool": pool or []}


POOL = [{"code": "sh600000", "tags": "半导体,芯片"}, {"code": "usAAPL", "tags": "消费电子,手机"}]
STATES = {
    "us": st(500, [{"code": "sh600000", "name": "甲", "price": 10.0, "shares": 50, "cost": 9.0},
                   {"code": "usAAPL", "name": "乙", "price": 20.0, "shares": 5, "cost": 20.0}],
             [{"date": "d1", "total": 1000}, {"date": "d2", "total": 1100},
              {"date": "d3", "total": 1000}, {"date": "d4", "total": 1050}], POOL),
    "cn_conservative": st(0, [{"code": "sh600000", "name": "甲", "price": 10.0, "shares": 100,
                               "cost": 10.0}], [], POOL),
    "cn_aggressive": st(1000, [], [], POOL),
}
rep = X.analyze(STATES, klines_fn=None, use_kline=False)
c = rep["accounts"]["us"]["concentration"]
chk("us 仓位 600/1100=54.5%", abs(c["posPct"] - 54.5) < 0.1 and c["nHold"] == 2, c)
chk("us top1=500/1100=45.5%", c["top1"] == 45.5, c)
chk("行业取 pool.tags 首项", c["topIndustry"] == "半导体" and c["topIndustryPct"] == 45.5, c)
chk("cnc 单票 100% top1、HHI=100", rep["accounts"]["cn_conservative"]["concentration"]["top1"] == 100.0
    and rep["accounts"]["cn_conservative"]["concentration"]["hhi"] == 100.0)
chk("空仓账户 concentration 正常返回", rep["accounts"]["cn_aggressive"]["concentration"]["posPct"] == 0.0)
e = rep["accounts"]["us"]["equity"]
chk("最大回撤 -9.09%", e["maxDrawdownPct"] == -9.09, e)
chk("最差/最好单日", e["worstDayPct"] == round((1000 / 1100 - 1) * 100, 2)
    and e["bestDayPct"] == 10.0, e)
chk("history<3 报错不编造", rep["accounts"]["cn_conservative"]["equity"].get("error"))
sh = rep["crossAccount"]["sharedHoldings"]
chk("跨账户共同持仓：sh600000", len(sh) == 1 and sh[0]["code"] == "sh600000"
    and set(sh[0]["accounts"]) == {"us", "cn_conservative"}, sh)
chk("合并行业敞口首位=半导体", rep["crossAccount"]["industryExposure"][0]["industry"] == "半导体", rep)


def bars_from_closes(closes):
    return [("2026-01-%02d" % (i + 1), c, c, c, c, 1000) for i, c in enumerate(closes)]


a = [10 + (i % 2) * 0.1 + i * 0.05 for i in range(40)]
b = [10 + (i % 2) * 0.1 + i * 0.06 for i in range(40)]   # 与 a 高度相关
KL = {"sh600000": bars_from_closes(a), "usAAPL": bars_from_closes(b)}
rep2 = X.analyze(STATES, klines_fn=lambda code: KL.get(code, []), use_kline=True)
cr = rep2["correlation"]
chk("相关性：一对高相关", len(cr["pairs"]) == 1 and cr["pairs"][0]["corr"] > 0.9, cr)
chk("缺日K的持仓进 missing、不编造", cr["missing"] == [], cr)
STATES2 = {k: v for k, v in STATES.items()}
STATES2["cn_conservative"] = st(0, [{"code": "sh600999", "name": "丙", "price": 5.0,
                                     "shares": 10, "cost": 5.0}], [], POOL)
rep3 = X.analyze(STATES2, klines_fn=lambda code: KL.get(code, []), use_kline=True)
chk("取不到日K → missing 记录", rep3["correlation"]["missing"] == ["sh600999"], rep3["correlation"])
chk("brief 输出含关键行", any("跨账户共同持仓" in x for x in X.brief(rep))
    and any("最大回撤" in x for x in X.brief(rep)), X.brief(rep))

print("合计 PASS %d / FAIL %d" % (_p, _f))
sys.exit(1 if _f else 0)
