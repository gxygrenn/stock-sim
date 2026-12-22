# -*- coding: utf-8 -*-
"""规则预检行测试（_intraday._precheck / _tech 服务端口径对齐，2026-12-20）。"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import _intraday as I

_p = _f = 0


def chk(name, cond, extra=""):
    global _p, _f
    if cond:
        _p += 1
        print("  PASS  %s" % name)
    else:
        _f += 1
        print("  FAIL  %s %s" % (name, extra))


CFG = {"stopLossPct": -6, "takeProfitPct": 20, "trailPct": 5, "trailArmPct": 0,
       "buyPct": 20, "minBuyAmount": 2000, "maxTotalPos": 92, "maxHold": 8,
       "headroomBuffer": 0.8, "sameDayBuyMax": 1}
ST = {"config": CFG}
CAP = {"ok": True, "cap": 12000.0, "minBuy": 2000, "maxHold": 8, "nHold": 5}
TECH_OK = {"ret20": 12.0, "pct": 1.5, "volRatio": 1.4, "bull": True, "newHigh20": True,
           "comps": ["多头排列", "相对强度高", "20日新高"], "last": 17.0, "stale": False,
           "dd20": -1.0, "atrPct": 2.5, "base": "2026-11-24"}


def item(code="sh600000", direction="买入", delta=3.0, reason="综合信号: 多头排列+1"):
    return {"code": code, "name": "测试", "direction": direction, "delta": delta,
            "reason": reason, "px": 17.0}


# 1) R1 达标 + R24 未触发
line, trig = I._precheck(item(), ST, CAP, TECH_OK, {}, -1.0)
chk("R1 达标 3 项且无触发", "R1达标[多头排列+相对强度高+20日新高" in line and trig == [], line)

# 2) delta 2.2 + 命中 2 项 → 等效达标
line, trig = I._precheck(item(delta=2.2), ST, CAP, dict(TECH_OK, comps=["多头排列", "20日新高"]), {}, -1.0)
chk("delta∈[2,2.5) 命中≥2 → 等效达标", "R1等效达标" in line and "R1" not in trig, line)

# 3) R24 触发（≥25%）/ R43 25~35% 双豁免 / R41 >35% 硬拦
line, trig = I._precheck(item(), ST, CAP, dict(TECH_OK, ret20=18.0, pct=1.0, volRatio=0.9), {}, -1.0)
chk("R24 未触发（R42：20日<25%）", "R24未触发" in line and "R24" not in trig and "R41" not in trig, line)
line, trig = I._precheck(item(), ST, CAP, dict(TECH_OK, ret20=27.0, pct=1.0, volRatio=0.9), {}, -1.0)
chk("R24 触发（25~35% 无动能双确认）", "R24触发" in line and "R24" in trig, line)
line, trig = I._precheck(item(), ST, CAP, dict(TECH_OK, ret20=27.0, pct=3.0, volRatio=1.5), {}, -1.0)
chk("R24 豁免（R43：25~35% 且 +2~5% 量比≥1.2）", "R24豁免" in line and "R24" not in trig and "R41" not in trig, line)
line, trig = I._precheck(item(), ST, CAP, dict(TECH_OK, ret20=38.0, pct=3.0, volRatio=1.8), {}, -1.0)
chk("R41 >35% 双豁免失效", "R41触发" in line and "R41" in trig and "R24" not in trig, line)

# 4) R19 跌停不追 / 缩量回踩 / 大盘 R12
line, trig = I._precheck(item(), ST, CAP, dict(TECH_OK, pct=-7.5), {}, -1.0)
chk("R19 跌停不追", "R19触发(跌停不追" in line and "R19" in trig, line)
line, trig = I._precheck(item(), ST, CAP, dict(TECH_OK, pct=-4.0, volRatio=0.7), {}, -1.0)
chk("R19 缩量回踩门槛+0.5", "R19触发(缩量回踩" in line and "R19" in trig, line)
line, trig = I._precheck(item(), ST, CAP, dict(TECH_OK, pct=-4.0, volRatio=1.3), {}, -1.0)
chk("R19 放量回踩不触发", "R19回踩放量" in line and "R19" not in trig, line)
line, trig = I._precheck(item(), ST, CAP, dict(TECH_OK, pct=-0.5), {}, -3.5)
chk("R12 大盘跌≥3% 门槛+0.5", "R12触发" in line and "R12" in trig, line)

# 5) R38 快讯驱动 / R39 熔断
line, trig = I._precheck(item(delta=3.0, reason="快讯: 某公司中标"), ST, CAP,
                         dict(TECH_OK, comps=["多头排列", "相对强度高"]), {}, -1.0)
chk("R38 快讯驱动分量不足触发", "R38触发" in line and "R38" in trig, line)
line, trig = I._precheck(item(), ST, CAP, TECH_OK, {}, -1.0,
                         {"recommendation": "COOLDOWN", "triggered_rules": [{"active_until": "2099-12-21T09:00:00"}]})
chk("R39 熔断禁买", "R39熔断禁买(COOLDOWN 至2099-12-21)" in line and "R39" in trig, line)
line, trig = I._precheck(item(), ST, CAP, TECH_OK, {}, -1.0,
                         {"recommendation": "COOLDOWN", "triggered_rules": [{"active_until": "2026-12-17T14:30:00"}]})
chk("R39 熔断已到期不再禁买", "R39" not in line and "R39" not in trig, line)

# 6) 持仓侧：R35 浮亏加仓 / R11 临界 / R10 止盈
hold = {"sh600000": {"code": "sh600000", "cost": 18.0, "price": 17.0, "shares": 100, "peak": 18.0}}
line, trig = I._precheck(item(), ST, CAP, TECH_OK, hold, -1.0)
chk("R35 浮亏加仓触发", "R35触发" in line and "R35" in trig, line)
hold2 = {"sh600000": {"code": "sh600000", "cost": 14.0, "price": 16.96, "shares": 100, "peak": 17.0}}
line, trig = I._precheck(item(), ST, CAP, dict(TECH_OK, last=16.96), hold2, -1.0)
chk("R11 止盈临界（累+21%≥20-2 且<20 例外）→ 实际≥20 走 R10", "R10触发" in line and "R10" in trig, line)
hold3 = {"sh600000": {"code": "sh600000", "cost": 14.0, "price": 16.5, "shares": 100, "peak": 17.0}}
line, trig = I._precheck(item(), ST, CAP, dict(TECH_OK, last=16.5), hold3, -1.0)
chk("R11 临界（累+17.9%，距 20% 线 2.1pp → 未触发）", "R11" not in trig, line)
hold4 = {"sh600000": {"code": "sh600000", "cost": 14.0, "price": 16.9, "shares": 100, "peak": 17.0}}
line, trig = I._precheck(item(), ST, CAP, dict(TECH_OK, last=16.9), hold4, -1.0)
chk("R11 临界（累+20.7% → R10）", "R10触发" in line, line)

# 7) 卖出方向：R36 浮亏未达止损 / R8 破止损 / R31 僵尸仓 / R37 快讯卖
h5 = {"sh600000": {"code": "sh600000", "cost": 18.0, "price": 17.1, "shares": 1000, "peak": 18.0}}
line, trig = I._precheck(item(direction="卖出", delta=0.5, reason="forced"), ST, CAP,
                         dict(TECH_OK, last=17.1), h5, -1.0, None, 100000)
chk("R36 浮亏-5%未达止损线按R22", "R36:浮亏未达止损线" in line and "R8" not in trig, line)
h6 = {"sh600000": {"code": "sh600000", "cost": 18.0, "price": 16.8, "shares": 1000, "peak": 18.0}}
line, trig = I._precheck(item(direction="卖出", delta=0.5, reason="forced"), ST, CAP,
                         dict(TECH_OK, last=16.8), h6, -1.0, None, 100000)
chk("R8 已破止损触发", "R8触发" in line and "R8" in trig, line)
z = dict(item(direction="卖出", delta=0.2, reason="zombie"), zombie=True)
line, trig = I._precheck(z, ST, CAP, dict(TECH_OK, bull=True, last=17.1), h5, -1.0, None, 100000)
chk("R31 满席腾位权重", "R31满席腾位(权重17.1%)" in line, line)
line, trig = I._precheck(item(direction="卖出", delta=2.5, reason="快讯: 某利空"), ST, CAP,
                         dict(TECH_OK, bull=True, pct=0.5, last=17.1), h5, -1.0)
chk("R37 快讯卖出无技术确认触发", "R37触发" in line and "R37" in trig, line)

# 8) _tech 对齐服务端 tech_score 口径：MA5>MA20>MA60（不是 MA5>MA10>MA20）、20日新高用 high
class FakeSrv:
    bars = []

    @staticmethod
    def fetch_kline(code, n=32):
        return list(FakeSrv.bars)


def mk_bars(kind):
    bars = []
    for i in range(70):
        d = "2026-%02d-%02d" % (1 + i // 28, 1 + i % 28)
        if kind == "bear":
            c = 200.0 - i * 1.0          # 单边下跌：MA5<MA20<MA60，非多头
            bars.append((d, c, c, c + 0.5, c - 2.0, 1000))
        else:
            c = 100.0 + i * 0.5          # 单边上涨
            bars.append((d, c - 0.2, c, c + (0.0 if i == 69 else 0.2), c - 1, 1000))
    return bars


I._SERVER = FakeSrv
I._TECH_CACHE.clear()
FakeSrv.bars = mk_bars("bear")
t = I._tech("sh600000")
chk("下跌序列：均线非多头（MA5<MA20<MA60）", t and t["bull"] is False and t["newHigh20"] is False, str(t and (t["bull"], t["newHigh20"])))
I._TECH_CACHE.clear()
FakeSrv.bars = mk_bars("bull")
t = I._tech("sh600000")
chk("上涨序列：多头排列 + 20日新高", t and t["bull"] is True and t["newHigh20"] is True, str(t and (t["bull"], t["newHigh20"])))
chk("tech 派生 comps 含 多头排列", t and "多头排列" in t["comps"], str(t and t["comps"]))
chk("_tech 取 80 根日K（r60 可算）", t and t["ret20"] > 0 and t["ma60"] < t["ma20"] < t["ma5"], str(t and (t["ret20"], t["ma5"], t["ma60"])))
chk("_tech 返回 20日涨幅基期日（bars[-21][0]）", t and t.get("base") == FakeSrv.bars[-21][0], str(t and t.get("base")))
chk("_tech 返回 ATR14%（R45 用）", t and t.get("atrPct") is not None and t["atrPct"] > 0, str(t and t.get("atrPct")))


# 9) R44 数据降级 / R45 高波动（2026-12-22）
line, trig = I._precheck(item(), ST, CAP, dict(TECH_OK, stale=True), {}, -1.0)
chk("R44 日K滞后 → 禁买", "R44数据降级禁买" in line and "R44" in trig, line)
line, trig = I._precheck(item(), ST, CAP, dict(TECH_OK, volRatio=None), {}, -1.0)
chk("R44 缺量比 → 禁买", "R44数据降级禁买" in line and "R44" in trig, line)
line, trig = I._precheck(item(), ST, CAP, None, {}, -1.0)
chk("R44 无日K → 禁买", "R44数据降级禁买" in line and "R44" in trig, line)
line, trig = I._precheck(item(), ST, CAP, dict(TECH_OK, atrPct=5.8), {}, -1.0)
chk("R45 ATR14%>5 → 禁买", "R45高波动禁买(ATR145.8%>5%)" in line and "R45" in trig, line)
line, trig = I._precheck(item(), ST, CAP, dict(TECH_OK, atrPct=4.9), {}, -1.0)
chk("R45 ATR4.9 不触发", "R45" not in trig and "ATR4.9%" in line, line)
srev = {"reviewLog": [
    {"code": "usNET", "verdict": "BUY", "reviewedAt": "2026-12-21 21:00:00",
     "priceAtReview": 120.0, "metrics": {"delta": 3.1}, "note": "旧记录"},
    {"code": "usNET", "verdict": "HOLD", "reviewedAt": "2026-12-22 07:00:00",
     "priceAtReview": 131.14, "metrics": {"delta": 4.4}, "qtyMode": None,
     "note": "这里是一大段上一轮的自由文本，不应被回放"}]}
lr = I._last_review(srev, "usNET")
chk("上次评审只取最新一条结构化字段", lr["verdict"] == "HOLD" and lr["price"] == 131.14
    and lr["delta"] == 4.4, str(lr))
br = I._brief_review(lr)
chk("结构化记忆不含上一轮 note 原文", "HOLD@131.14" in br and "4.4" in br and "自由文本" not in br, br)

print("\nprecheck: %d passed, %d failed" % (_p, _f))
sys.exit(1 if _f else 0)
