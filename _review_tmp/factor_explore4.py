# -*- coding: utf-8 -*-
"""补测 VCP / 布林挤压（DSA quant_factors 两个形态因子）在 30 日放行候选上的表现。"""
import sys, statistics as st
from collections import defaultdict
sys.path.insert(0, r"C:\Users\49928\WorkBuddy\2026-09-30-19-04-40\_review_tmp")
import factor_explore as F

data = {c: F.clean(o["bars"]) for c, o in F.CACHE.items() if len(o["bars"]) >= 90}


def vcp_ratio(bars, i):
    if i < 31:
        return None
    rec = [bars[k] for k in range(i - 10, i)]      # 剔除当日：前 10 根
    pri = [bars[k] for k in range(i - 31, i - 11)]
    r1 = (max(b[3] for b in rec) - min(b[4] for b in rec)) / (sum(b[2] for b in rec) / 10)
    r2 = (max(b[3] for b in pri) - min(b[4] for b in pri)) / (sum(b[2] for b in pri) / 20)
    return r1 / r2 if r2 > 0 else None


def boll_squeeze(bars, i):
    if i < 21:
        return None, None
    cl = [b[2] for b in bars[:i + 1]]
    def bw(j):
        seg = cl[j - 19:j + 1]
        mid = sum(seg) / 20
        var = sum((x - mid) ** 2 for x in seg) / 20
        sd = var ** 0.5
        return (4 * sd) / mid * 100 if mid > 0 else 0
    cur = bw(i)
    hist = [bw(j) for j in range(max(20, i - 59), i)]   # 剔除当日
    hist.sort()
    p25 = hist[len(hist) // 4] if hist else 6.0
    squeeze = bool(cur <= max(6.0, p25 * 1.1) and cur < 12)
    prev_bw = bw(i - 1) if i >= 21 else cur
    prior_squeeze = False
    if i >= 22:
        h2 = [bw(j) for j in range(max(20, i - 60), i - 1)]
        h2.sort()
        p2 = h2[len(h2) // 4] if h2 else 6.0
        prior_squeeze = bool(prev_bw <= max(6.0, p2 * 1.1) and prev_bw < 12)
    breakout = bool(prior_squeeze and cur > prev_bw * 1.05 and cl[i] > max(cl[i - 20:i]))
    return squeeze, breakout


ev = []
for code, bars in data.items():
    n = len(bars)
    for i in range(max(65, n - 30), n - 6):
        f = F.features(bars, i)
        if not f:
            continue
        sq, bo = boll_squeeze(bars, i)
        f["vcp"] = vcp_ratio(bars, i)
        f["sq"] = sq
        f["bo"] = bo
        ev.append(("us" if code.startswith("us") else "cn", bars[i][0], code, f,
                   (bars[i + 5][2] / bars[i][2] - 1) * 100))
bm = defaultdict(list)
for m, d, c, f, r in ev:
    bm[(m, d)].append(r)
bench = {k: st.mean(v) for k, v in bm.items()}


def adm(f):
    if f["comps"] < 2:
        return False
    if f["r20"] > 35:
        return False
    if f["r20"] >= 25 and not (f["pct"] is not None and 2 <= f["pct"] < 5 and f["vr"] and f["vr"] >= 1.2):
        return False
    return True


A = [e for e in ev if adm(e[3]) and not (e[3]["atr_pct"] and e[3]["atr_pct"] > 5)]
print("样本 n=%d" % len(A))
for tag, cond in [
    ("VCP<0.65 收缩", lambda f: f["vcp"] is not None and f["vcp"] < 0.65),
    ("布林挤压", lambda f: f["sq"]),
    ("布林挤压释放突破", lambda f: f["bo"]),
]:
    s = [e for e in A if cond(e[3])]
    print("  %-14s %s | 超额 %s" % (tag, F.stats([e[4] for e in s]),
                                 F.stats([e[4] - bench[(e[0], e[1])] for e in s])))
