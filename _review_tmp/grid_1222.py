# -*- coding: utf-8 -*-
"""2026-12-22 参数网格：R45(ATR14%) 与 R41(20日涨幅上限)/R24 门槛，30 日样本前向 5 日收益。"""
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
dates = sorted({e["d"] for e in ev})
mid = dates[len(dates) // 2]
print("样本 %d 只 事件 %d 日期 %s..%s 前半窗截至 %s" % (len(data), len(ev), dates[0], dates[-1], mid))


def summ(rows):
    if not rows:
        return "n=  0"
    v = [e["fwd"] for e in rows]
    x = [e["ex"] for e in rows]
    return "n=%3d 均值%+6.2f%% 中位%+6.2f%% 胜率%5.1f%% 超额%+6.2f%%" % (
        len(v), st.mean(v), st.median(v), sum(1 for t in v if t > 0) / len(v) * 100, st.mean(x))


base = [e for e in ev if e["f"]["comps"] >= 2]
print("\n[A] R1(分量≥2) 全集:", summ(base))


def gate(e, atr_max, r41_cap, r24_th=25.0):
    f = e["f"]
    if f["comps"] < 2:
        return False
    a = f["atr_pct"]
    if atr_max is not None and (a is None or a > atr_max):
        return False
    r20 = f["r20"]
    if r41_cap is not None and r20 > r41_cap:
        return False
    if r20 >= r24_th:
        dual = (f["pct"] is not None and 2.0 <= f["pct"] < 5.0 and f["vr"] and f["vr"] >= 1.2)
        if not dual:
            return False
    return True


print("\n[B] 单因子分桶（在 R1 分量≥2 上，不叠 R24/R41/R45）")
for lo, hi in ((0, 3.5), (3.5, 4.5), (4.5, 5.0), (5.0, 6.0), (6.0, 7.0), (7.0, 8.0), (8.0, 99)):
    s = [e for e in base if e["f"]["atr_pct"] is not None and lo <= e["f"]["atr_pct"] < hi]
    print("  ATR %4.1f-%4.1f: %s" % (lo, hi, summ(s)))
for lo, hi in ((0, 16), (16, 25), (25, 35), (35, 50), (50, 70), (70, 999)):
    s = [e for e in base if lo <= e["f"]["r20"] < hi]
    print("  R20 %3d-%3d%%: %s" % (lo, hi, summ(s)))

print("\n[C] 当前基线（ATR≤5 / R41=35 / R24=25）:", summ([e for e in base if gate(e, 5, 35)]))
print("    仅撤 R45（ATR 不限 / R41=35）:", summ([e for e in base if gate(e, None, 35)]))
print("    仅放 R41=50（ATR≤5）:", summ([e for e in base if gate(e, 5, 50)]))
print("    仅放 R41=60（ATR≤5）:", summ([e for e in base if gate(e, 5, 60)]))
print("    仅撤 R41（ATR≤5）:", summ([e for e in base if gate(e, 5, None)]))
print("    仅放 R45=6（R41=35）:", summ([e for e in base if gate(e, 6, 35)]))
print("    仅放 R45=7（R41=35）:", summ([e for e in base if gate(e, 7, 35)]))

grid = []
for atr in (5, 6, 7, 8, None):
    for cap in (35, 50, 60, 80, None):
        for th in (25, 40, 999):
            if cap is not None and cap < th:
                continue
            rows = [e for e in base if gate(e, atr, cap, th)]
            if len(rows) < 20:
                continue
            h1 = [e for e in rows if e["d"] <= mid]
            h2 = [e for e in rows if e["d"] > mid]
            grid.append((st.mean([e["ex"] for e in rows]), atr, cap, th, rows, h1, h2))
grid.sort(key=lambda x: (-x[0], -len(x[4])))
print("\n[D] 网格（按超额均值降序，n≥20）")
for exm, atr, cap, th, rows, h1, h2 in grid[:18]:
    print("  ATR≤%-4s 20日≤%-4s 豁免区≥%-3s: %s | 前半窗超额%+5.2f%% 后半窗超额%+5.2f%% | cn %s us %s" % (
        atr if atr else "不设", cap if cap else "不设", "为25(旧)" if th == 25 else ("40" if th == 40 else "不豁免"),
        summ(rows), st.mean([e["ex"] for e in h1]) if h1 else 0,
        st.mean([e["ex"] for e in h2]) if h2 else 0,
        summ([e for e in rows if e["mkt"] == "cn"]), summ([e for e in rows if e["mkt"] == "us"])))
