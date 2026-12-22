# -*- coding: utf-8 -*-
"""30 日退出规则反事实回测：现行 -6% 硬止损 + 5% 移动止盈 + 20% 半仓止盈 vs ATR 波动率自适应 trail。"""
import sys, statistics as st
from collections import defaultdict
sys.path.insert(0, r"C:\Users\49928\WorkBuddy\2026-09-30-19-04-40\_review_tmp")
import factor_explore as F

data = {c: F.clean(o["bars"]) for c, o in F.CACHE.items() if len(o["bars"]) >= 90}
H = 10


def adm(f):
    if f["comps"] < 2:
        return False
    r = f["r20"]
    if r > 35:
        return False
    if r >= 25 and not (f["pct"] is not None and 2 <= f["pct"] < 5 and f["vr"] and f["vr"] >= 1.2):
        return False
    if f["atr_pct"] and f["atr_pct"] > 5:      # 候选新闸门 R45：剔除高波动
        return False
    return True


events = []
for code, bars in data.items():
    n = len(bars)
    for i in range(max(65, n - 30), n - 12):
        f = F.features(bars, i)
        if f and adm(f):
            events.append((code, bars, i, f))
print("样本事件（放行 + 剔除 ATR>5 后，含完整 10 根前瞻）：n=%d" % len(events))


def sim(bars, i, hard=-6.0, trail=5.0, tp=20.0, tp_half=True, trail_atr_k=None,
        trail_min=5.0, trail_cap=99.0):
    entry = bars[i + 1][1]
    qty = 1.0
    cash = 0.0
    peak = entry
    tp_done = False
    end = min(i + H, len(bars) - 1)
    trail_dist = trail
    if trail_atr_k is not None and bars[i][2] > 0:
        # 入场时的 ATR%（前一日口径），trail 距离随波动放大/收窄
        tr, atr = F.atr_series(bars[:i + 2], 14)
        ap = (atr[i] / bars[i][2] * 100) if atr[i] else None
        if ap:
            trail_dist = min(max(trail_atr_k * ap, trail_min), trail_cap)
    for j in range(i + 1, end + 1):
        o, h, l, c = bars[j][1], bars[j][3], bars[j][4], bars[j][2]
        hard_px = entry * (1 + hard / 100.0) if hard is not None else None
        armed = peak > entry
        trail_px = peak * (1 - trail_dist / 100.0) if (armed and trail_dist) else None
        levels = [x for x in (hard_px, trail_px) if x is not None]
        if levels and l <= max(levels):
            lvl = max(levels)
            fill = min(o, lvl)
            cash += qty * fill
            qty = 0.0
            break
        if tp is not None and not tp_done and h >= entry * (1 + tp / 100.0):
            tp_px = entry * (1 + tp / 100.0)
            fill = max(o, tp_px) if o > tp_px else tp_px
            sell = qty * (0.5 if tp_half else 1.0)
            cash += sell * fill
            qty -= sell
            tp_done = True
            if qty <= 1e-12:
                break
        peak = max(peak, h)
    if qty > 0:
        cash += qty * bars[end][2]
    return (cash / entry - 1) * 100


VAR = [
    ("V0 持有到期", dict(hard=None, trail=None, tp=None)),
    ("V1 现行(-6/5%trail/20%半仓)", dict(hard=-6, trail=5, tp=20, tp_half=True)),
    ("V2 -6/5%trail 无TP", dict(hard=-6, trail=5, tp=None)),
    ("V3 -6/trail1.5ATR(3~8)/TP", dict(hard=-6, trail_atr_k=1.5, trail_min=3, trail_cap=8, tp=20, tp_half=True)),
    ("V4 -6/trail2.0ATR(3~10)/TP", dict(hard=-6, trail_atr_k=2.0, trail_min=3, trail_cap=10, tp=20, tp_half=True)),
    ("V5 -6/trail2.5ATR(4~10)/TP", dict(hard=-6, trail_atr_k=2.5, trail_min=4, trail_cap=10, tp=20, tp_half=True)),
    ("V6 -6/trail1.0ATR(2.5~6)/TP", dict(hard=-6, trail_atr_k=1.0, trail_min=2.5, trail_cap=6, tp=20, tp_half=True)),
    ("V7 -8/trail1.5ATR(3~8)/TP", dict(hard=-8, trail_atr_k=1.5, trail_min=3, trail_cap=8, tp=20, tp_half=True)),
]
for name, kw in VAR:
    rs = [sim(bars, i, **kw) for _, bars, i, _ in events]
    win = sum(1 for r in rs if r > 0) / len(rs) * 100
    print("  %-30s n=%d 均值%+6.2f%% 中位%+6.2f%% 胜率%5.1f%% 最好%+6.1f%% 最差%+6.1f%%" % (
        name, len(rs), st.mean(rs), st.median(rs), win, max(rs), min(rs)))

# 分市场
for name, kw in VAR:
    row = []
    for mkt in ("cn", "us"):
        sub = [(bars, i) for code, bars, i, f in events if (code.startswith("us") == (mkt == "us"))]
        rs = [sim(bars, i, **kw) for bars, i in sub]
        row.append("%s n=%d 均值%+.2f%%" % (mkt, len(rs), st.mean(rs) if rs else 0))
    print("  %-30s %s" % (name, " | ".join(row)))
