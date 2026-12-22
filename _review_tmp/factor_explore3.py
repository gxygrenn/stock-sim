# -*- coding: utf-8 -*-
import sys, statistics as st
from collections import defaultdict, Counter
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
print("ATR%% 分桶（放行后候选 n=%d）" % len(A))
buckets = [(0, 2), (2, 3), (3, 4), (4, 5), (5, 6), (6, 99)]
for lo, hi in buckets:
    s = [e for e in A if e[3]["atr_pct"] is not None and lo <= e[3]["atr_pct"] < hi]
    print("  ATR %2d~%2d%% %s | 超额 %s" % (lo, hi, F.stats([e[4] for e in s]),
                                         F.stats([e[4] - bench[(e[0], e[1])] for e in s])))
print("ATR>5 涉及标的：", Counter(e[2] for e in A if e[3]["atr_pct"] and e[3]["atr_pct"] > 5).most_common(12))
print("ATR>5 的 ret20 分布：", [round(e[3]["r20"], 1) for e in A if e[3]["atr_pct"] and e[3]["atr_pct"] > 5])
print("ATR>5 的当日 pct 分布：", [round(e[3]["pct"], 1) for e in A if e[3]["atr_pct"] and e[3]["atr_pct"] > 5])
rest = [e for e in A if not (e[3]["atr_pct"] and e[3]["atr_pct"] > 5)]
print("剔除 ATR>5 后：", F.stats([e[4] for e in rest]),
      "| 超额", F.stats([e[4] - bench[(e[0], e[1])] for e in rest]))
# 阈值扫描
for th in (3.5, 4.0, 4.5, 5.0, 5.5, 6.0):
    s = [e for e in A if e[3]["atr_pct"] and e[3]["atr_pct"] > th]
    r2 = [e for e in A if not (e[3]["atr_pct"] and e[3]["atr_pct"] > th)]
    print("  th=%.1f 拦%3d 拦后均值%+.2f%% 未拦均值%+.2f%%" % (
        th, len(s), st.mean([e[4] for e in s]) if s else 0,
        st.mean([e[4] for e in r2]) if r2 else 0))
