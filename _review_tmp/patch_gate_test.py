# -*- coding: utf-8 -*-
"""更新 _test_review_gate.py：阈值用例对齐 R42/R43（20日 25%/35%），保留原意图。"""
import io

p = r"C:\Users\49928\WorkBuddy\2026-09-30-19-04-40\multi-market\_test_review_gate.py"
t = io.open(p, encoding="utf-8").read()
reps = [
    ('chk("R41 20日>25% → 拦", "R41" in gate(tech=dict(TECH, ret20=30.0)))',
     'chk("R41 20日>35% → 拦", "R41" in gate(tech=dict(TECH, ret20=38.0)))'),
    ('chk("R24 20日16%+量比不足 → 拦", "R24" in gate(tech=dict(TECH, ret20=20.0, pct=1.0, volRatio=1.5)))',
     'chk("R24 20日≥25%+无动能 → 拦", "R24" in gate(tech=dict(TECH, ret20=26.0, pct=1.0, volRatio=1.5)))'),
    ('chk("R24 当日+3% 量比1.3 双确认 → 不拦",\n    "R24" not in gate(tech=dict(TECH, ret20=20.0, pct=3.0, volRatio=1.3)))',
     'chk("R24 当日+3% 量比1.3 双确认 → 不拦",\n    "R24" not in gate(tech=dict(TECH, ret20=26.0, pct=3.0, volRatio=1.3)))'),
    ('chk("R24 当日+6% 不算双确认 → 拦", "R24" in gate(tech=dict(TECH, ret20=20.0, pct=6.0, volRatio=1.6)))',
     'chk("R24 当日+6% 不算双确认 → 拦", "R24" in gate(tech=dict(TECH, ret20=26.0, pct=6.0, volRatio=1.6)))'),
    ('I._tech = lambda code: (dict(TECH, ret20=30.0) if code == "usAAPL" else dict(TECH))',
     'I._tech = lambda code: (dict(TECH, ret20=38.0) if code == "usAAPL" else dict(TECH))'),
]
for a, b in reps:
    assert a in t, a
    t = t.replace(a, b)
io.open(p, "w", encoding="utf-8").write(t)
print("gate test aligned")
