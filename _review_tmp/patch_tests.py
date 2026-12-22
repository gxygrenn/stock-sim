# -*- coding: utf-8 -*-
"""一次性：更新 _test_precheck.py 与 _test_review_gate.py 以覆盖 R44/R45/基期/结构化记忆。"""
import io

p = r"C:\Users\49928\WorkBuddy\2026-09-30-19-04-40\multi-market\_test_precheck.py"
s = io.open(p, encoding="utf-8").read()
old = '''TECH_OK = {"ret20": 12.0, "pct": 1.5, "volRatio": 1.4, "bull": True, "newHigh20": True,
           "comps": ["多头排列", "相对强度高", "20日新高"], "last": 17.0, "stale": False, "dd20": -1.0}'''
new = '''TECH_OK = {"ret20": 12.0, "pct": 1.5, "volRatio": 1.4, "bull": True, "newHigh20": True,
           "comps": ["多头排列", "相对强度高", "20日新高"], "last": 17.0, "stale": False,
           "dd20": -1.0, "atrPct": 2.5, "base": "2026-11-24"}'''
assert old in s
s = s.replace(old, new)

add = '''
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
    {"code": "usNET", "verdict": "HOLD", "reviewedAt": "2026-12-22 07:00:00",
     "priceAtReview": 131.14, "metrics": {"delta": 4.4}, "qtyMode": None,
     "note": "这里是一大段上一轮的自由文本，不应被回放"},
    {"code": "usNET", "verdict": "BUY", "reviewedAt": "2026-12-21 21:00:00",
     "priceAtReview": 120.0, "metrics": {"delta": 3.1}, "note": "旧记录"}]}
lr = I._last_review(srev, "usNET")
chk("上次评审只取最新一条结构化字段", lr["verdict"] == "HOLD" and lr["price"] == 131.14
    and lr["delta"] == 4.4, str(lr))
br = I._brief_review(lr)
chk("结构化记忆不含上一轮 note 原文", "HOLD@131.14" in br and "4.4" in br and "自由文本" not in br, br)

'''
marker = 'print("\\nprecheck: %d passed, %d failed" % (_p, _f))'
assert marker in s
s = s.replace(marker, add + marker)

old2 = '''chk("_tech 取 80 根日K（r60 可算）", t and t["ret20"] > 0 and t["ma60"] < t["ma20"] < t["ma5"], str(t and (t["ret20"], t["ma5"], t["ma60"])))'''
new2 = old2 + '''
chk("_tech 返回 20日涨幅基期日（bars[-21][0]）", t and t.get("base") == FakeSrv.bars[-21][0], str(t and t.get("base")))
chk("_tech 返回 ATR14%（R45 用）", t and t.get("atrPct") is not None and t["atrPct"] > 0, str(t and t.get("atrPct")))'''
assert old2 in s
s = s.replace(old2, new2)
io.open(p, "w", encoding="utf-8").write(s)

# ---- _test_review_gate.py ----
p2 = r"C:\Users\49928\WorkBuddy\2026-09-30-19-04-40\multi-market\_test_review_gate.py"
t = io.open(p2, encoding="utf-8").read()
o3 = '''TECH = {"ret20": 8.0, "pct": 1.0, "volRatio": 1.5, "comps": ["多头排列", "相对强度高"],
        "last": 100.0, "stale": False}'''
n3 = '''TECH = {"ret20": 8.0, "pct": 1.0, "volRatio": 1.5, "comps": ["多头排列", "相对强度高"],
        "last": 100.0, "stale": False, "atrPct": 2.0, "base": "2026-11-24"}'''
assert o3 in t
t = t.replace(o3, n3)
o4 = '''chk("stale 日K 不启用技术面拦截", gate(tech=dict(TECH, stale=True, ret20=30.0, pct=-9.0)) == [])'''
n4 = '''chk("stale 日K → R44 数据降级禁买（fail-closed）",
    gate(tech=dict(TECH, stale=True, ret20=30.0, pct=-9.0)) == ["R44"])
chk("无 tech（取数失败）→ R44", gate(tech=None) == ["R44"])
chk("缺 atrPct → R44", "R44" in gate(tech=dict(TECH, atrPct=None)))
chk("ATR14% 5.8 > 5 → R45", "R45" in gate(tech=dict(TECH, atrPct=5.8)))
chk("ATR14% 4.9 不触发 R45", "R45" not in gate(tech=dict(TECH, atrPct=4.9)))'''
assert o4 in t
t = t.replace(o4, n4)
io.open(p2, "w", encoding="utf-8").write(t)
print("tests updated")
