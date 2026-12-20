# -*- coding: utf-8 -*-
"""note 数值落地校验测试（_note_grounding.py，2026-12-20）。"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import _note_grounding as G

_p = _f = 0


def chk(name, cond, extra=""):
    global _p, _f
    if cond:
        _p += 1
        print("  PASS  %s" % name)
    else:
        _f += 1
        print("  FAIL  %s %s" % (name, extra))


S = {"cash": 49000, "holdings": [
    {"code": "sh600000", "price": 10.0, "shares": 1000, "cost": 11.0, "peak": 12.0}]}
HOLD = S["holdings"][0]
TECH = {"pct": 0.2, "ret20": 16.0, "volRatio": 0.49, "last": 10.0, "stale": False}

ev = G.build_evidence(S, {}, {"delta": 3.4}, TECH, HOLD)
chk("证据表：delta 取队列值", ev["delta"] == 3.4, ev)
chk("证据表：累=-9.09%", ev["cum"] == -9.09, ev)
chk("证据表：权重=10000/59000", abs(ev["weight"] - 16.95) < 0.01, ev)
chk("证据表：回撤=-16.67%", ev["dd"] == -16.67, ev)
chk("证据表：均价=cost", ev["cost"] == 11.0 and ev["price"] == 10.0, ev)
chk("证据表：总仓位", abs(ev["posPct"] - 16.95) < 0.01, ev)

note = "恒生 delta3.4，当日+0.2%，20日+16%，量比0.49，累-9.1%，权重17%，现价10.00低于均价11.00。"
res = G.check(note, ev)
chk("数字全部一致 → ok", res["ok"] and res["checked"] >= 7, res)

res = G.check("恒生 delta3.4，量比1.35，累-2.0%。", ev)
fields = sorted(x["field"] for x in res["mismatches"])
chk("量比/累 写错 → 两项 mismatch", fields == ["cum", "volRatio"], res)
chk("mismatch 带实测值", {x["field"]: x["actual"] for x in res["mismatches"]}["volRatio"] == 0.49, res)

res = G.check("量比1.90，再确认量比1.90，30日+16%。", ev)
chk("同字段同值重复报错只记一次", len([x for x in res["mismatches"] if x["field"] == "volRatio"]) == 1, res)
chk("30日+16% 不误配 20日", not [x for x in res["mismatches"] if x["field"] == "ret20"], res)

# stale 日K：量比不可信 → 不比对
ev2 = G.build_evidence(S, {}, {"delta": 1.0},
                       dict(TECH, stale=True, volRatio=0.49), HOLD)
chk("stale 时量比不参与比对", ev2["volRatio"] is None and G.check("量比1.9", ev2)["ok"], ev2)

# 无持仓：cum/weight/cost/dd 都不比对
ev3 = G.build_evidence(S, {}, {"delta": 2.0}, TECH, None)
chk("无持仓不对 cum/weight 报错", ev3["cum"] is None and G.check("累-5%，权重30%", ev3)["ok"], ev3)
chk("brief 输出差异摘要", "数值不符" in G.brief(res), G.brief(res))

print("合计 PASS %d / FAIL %d" % (_p, _f))
sys.exit(1 if _f else 0)
