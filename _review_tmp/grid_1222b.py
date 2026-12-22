# -*- coding: utf-8 -*-
"""高波动(ATR>5) 候选细分与条件豁免检验。"""
import sys, statistics as st
from collections import defaultdict
sys.path.insert(0, r"C:\Users\49928\WorkBuddy\2026-09-30-19-04-40\_review_tmp")
sys.stdout.reconfigure(encoding="utf-8")
import factor_explore as F

data = {c: F.clean(o["bars"]) for c, o in F.CACHE.items() if len(o.get("bars") or []) >= 90}
ev = []
for code, bars in data.items():
    n = len(bars)
    for i in range(max(65, n - 30), n - 6):
        f = F.features(bars, i)
        if not f:
            continue
        ev.append({"mkt": "us" if code.startswith("us") else "cn", "d": bars[i][0], "code": code,
                   "f": f, "fwd": (bars[i + 5][2] / bars[i][2] - 1) * 100})
bm = defaultdict(list)
for e in ev:
    bm[(e["mkt"], e["d"])].append(e["fwd"])
bench = {k: st.mean(v) for k, v in bm.items()}
for e in ev:
    e["ex"] = e["fwd"] - bench[(e["mkt"], e["d"])]


def summ(rows):
    if not rows:
        return "n=  0"
    v = [e["fwd"] for e in rows]
    x = [e["ex"] for e in rows]
    return "n=%3d 均值%+6.2f%% 中位%+6.2f%% 胜率%5.1f%% 超额%+6.2f%%" % (
        len(v), st.mean(v), st.median(v), sum(1 for t in v if t > 0) / len(v) * 100, st.mean(x))


base = [e for e in ev if e["f"]["comps"] >= 2
        and not (e["f"]["r20"] > 35)
        and not (e["f"]["r20"] >= 25 and not (e["f"]["pct"] is not None and 2 <= e["f"]["pct"] < 5 and e["f"]["vr"] and e["f"]["vr"] >= 1.2))]
hi = [e for e in base if e["f"]["atr_pct"] and e["f"]["atr_pct"] > 5]
lo = [e for e in base if e["f"]["atr_pct"] and e["f"]["atr_pct"] <= 5]
print("hi(ATR>5):", summ(hi))
print("lo(ATR<=5):", summ(lo))
for tag, cond in [
    ("分量==5", lambda f: f["comps"] >= 5),
    ("分量==4", lambda f: f["comps"] == 4),
    ("分量==3", lambda f: f["comps"] == 3),
    ("r20<25", lambda f: f["r20"] < 25),
    ("r20>=25", lambda f: f["r20"] >= 25),
    ("当日pct>=0", lambda f: f["pct"] >= 0),
    ("当日pct>=2", lambda f: f["pct"] >= 2),
    ("当日pct<0", lambda f: f["pct"] < 0),
    ("量比>=1.2", lambda f: f["vr"] and f["vr"] >= 1.2),
    ("量比<1.2", lambda f: not f["vr"] or f["vr"] < 1.2),
    ("r60<20", lambda f: f["r60"] < 20),
    ("r60>=20", lambda f: f["r60"] >= 20),
    ("dd60>-10", lambda f: f["dd60"] > -10),
    ("dd60<=-10", lambda f: f["dd60"] <= -10),
    ("adx<25", lambda f: f["adx"] is not None and f["adx"] < 25),
    ("adx>=25", lambda f: f["adx"] is not None and f["adx"] >= 25),
]:
    print("  %-10s %s" % (tag, summ([e for e in hi if cond(e["f"])])))
print("\n条件豁免组合（ATR>5 桶内，n>=5）")
conds = [
    ("分量>=4", lambda f: f["comps"] >= 4),
    ("分量>=4 且 pct>=0", lambda f: f["comps"] >= 4 and f["pct"] >= 0),
    ("分量>=4 且 量比>=1.2", lambda f: f["comps"] >= 4 and f["vr"] and f["vr"] >= 1.2),
    ("pct>=2 且 量比>=1.2", lambda f: f["pct"] >= 2 and f["vr"] and f["vr"] >= 1.2),
    ("r20<25 且 pct>=0", lambda f: f["r20"] < 25 and f["pct"] >= 0),
    ("r20<25 且 pct>=2", lambda f: f["r20"] < 25 and f["pct"] >= 2),
    ("r20<16", lambda f: f["r20"] < 16),
    ("r60<20 且 量比>=1.2", lambda f: f["r60"] < 20 and f["vr"] and f["vr"] >= 1.2),
    ("dd60>-10 且 pct>=0", lambda f: f["dd60"] > -10 and f["pct"] >= 0),
    ("ATR<=6 且 分量>=4", lambda f: f["atr_pct"] <= 6 and f["comps"] >= 4),
    ("ATR<=6 且 r20<25", lambda f: f["atr_pct"] <= 6 and f["r20"] < 25),
]
for tag, cond in conds:
    print("  %-20s %s" % (tag, summ([e for e in hi if cond(e["f"])])))

print("\n全部 base 下各 ATR 阈值（含 R24/R41 现行）")
for th in (3.5, 4.0, 4.5, 5.0, 5.5, 6.0, 6.5, 7.0, 8.0, 99):
    rows = [e for e in base if e["f"]["atr_pct"] is not None and e["f"]["atr_pct"] <= th]
    print("  ATR<=%4.1f: %s" % (th, summ(rows)))
