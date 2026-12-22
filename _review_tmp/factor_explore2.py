# -*- coding: utf-8 -*-
import sys, statistics as st
from collections import defaultdict
sys.path.insert(0, r"C:\Users\49928\WorkBuddy\2026-09-30-19-04-40\_review_tmp")
import factor_explore as F

data = {c: F.clean(o["bars"]) for c, o in F.CACHE.items() if len(o["bars"]) >= 90}
ev = []
for code, bars in data.items():
    n = len(bars)
    for i in range(max(65, n - 30), n - 6):
        f = F.features(bars, i)
        if not f:
            continue
        ev.append(("us" if code.startswith("us") else "cn", bars[i][0], code, f,
                   (bars[i + 5][2] / bars[i][2] - 1) * 100))
bm = defaultdict(list)
for m, d, c, f, r in ev:
    bm[(m, d)].append(r)
bench = {k: st.mean(v) for k, v in bm.items()}


def adm(f):
    if f["comps"] < 2:
        return False
    r = f["r20"]
    if r > 35:
        return False
    if r >= 25 and not (f["pct"] is not None and 2 <= f["pct"] < 5 and f["vr"] and f["vr"] >= 1.2):
        return False
    return True


A = [e for e in ev if adm(e[3])]
print("R1达标+R24/R41放行后候选 n=", len(A), F.stats([e[4] for e in A]),
      "超额", F.stats([e[4] - bench[(e[0], e[1])] for e in A]))
for tag, cond in [
    ("ATR%>5", lambda f: f["atr_pct"] and f["atr_pct"] > 5),
    ("ATR%>4.5", lambda f: f["atr_pct"] and f["atr_pct"] > 4.5),
    ("ATR%>4", lambda f: f["atr_pct"] and f["atr_pct"] > 4),
    ("ATR%<=3", lambda f: f["atr_pct"] and f["atr_pct"] <= 3),
    ("MFI>=80", lambda f: f["mfi"] is not None and f["mfi"] >= 80),
    ("MFI>=75", lambda f: f["mfi"] is not None and f["mfi"] >= 75),
    ("MFI>=85", lambda f: f["mfi"] is not None and f["mfi"] >= 85),
    ("MFI 55~80", lambda f: f["mfi"] is not None and 55 <= f["mfi"] < 80),
    ("Donchian", lambda f: f["donch"] is True),
    ("OBV rising", lambda f: f["obv"] == "rising"),
    ("ADX>=25", lambda f: f["adx"] is not None and f["adx"] >= 25),
    ("VWAP 0~5", lambda f: f["vwap_bias"] is not None and 0 <= f["vwap_bias"] <= 5),
]:
    s = [e for e in A if cond(e[3])]
    print("%-12s %s | 超额 %s" % (tag, F.stats([e[4] for e in s]),
                                F.stats([e[4] - bench[(e[0], e[1])] for e in s])))

for tag, cond in [("ATR%>5", lambda f: f["atr_pct"] and f["atr_pct"] > 5),
                  ("MFI>=80", lambda f: f["mfi"] is not None and f["mfi"] >= 80),
                  ("ATR%>4.5", lambda f: f["atr_pct"] and f["atr_pct"] > 4.5)]:
    for m in ("cn", "us"):
        s = [e for e in A if e[0] == m and cond(e[3])]
        print(tag, m, F.stats([e[4] for e in s]))
    s = [e for e in A if cond(e[3])]
    dates = sorted({e[1] for e in s})
    if dates:
        mid = dates[len(dates) // 2]
        for lbl, sel in (("前半", [e for e in s if e[1] <= mid]),
                         ("后半", [e for e in s if e[1] > mid])):
            print(tag, lbl, F.stats([e[4] for e in sel]))
print("A date range", min(e[1] for e in A), max(e[1] for e in A), "events", len(A))
