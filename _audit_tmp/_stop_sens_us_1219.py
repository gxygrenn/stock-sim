# -*- coding: utf-8 -*-
import json, sys
sys.stdout.reconfigure(encoding="utf-8")
ROOT = r"C:\Users\49928\WorkBuddy\2026-09-30-19-04-40"
KLC = json.load(open(ROOT + r"\_audit_tmp\kl_cache_us_1219.json"))
s = json.load(open(ROOT + r"\_audit_tmp\state_us_1219.json", encoding="utf-8"))
LOTS = []
for t in sorted(s["trades"], key=lambda x: x["time"]):
    if t["side"] != "买入" or t["time"][:10] < "2026-11-17":
        continue
    code = t["code"]
    if code not in KLC:
        continue
    bars = [tuple(b) for b in KLC[code] if b[0] >= t["time"][:10]]
    if bars:
        LOTS.append({"code": code, "name": t["name"], "date": t["time"][:10],
                     "qty": int(t["qty"]), "px": float(t["price"]), "bars": bars})


def sim(lot, stop, take, frac, trail, arm):
    cost, qty = lot["px"], lot["qty"]
    rem, cash, peak, tp_done = float(qty), 0.0, cost, False
    stop_p, tp_p = cost * (1 + stop / 100), cost * (1 + take / 100)
    for i, b in enumerate(lot["bars"]):
        if i == 0:
            peak = max(peak, b[3])
            continue
        d, o, c, h, l = b[0], b[1], b[2], b[3], b[4]
        if l <= stop_p:
            cash += rem * min(o, stop_p)
            return cash - qty * cost, "止损"
        if not tp_done and h >= tp_p:
            sell = rem if frac >= 0.999 else min(rem, max(1.0, round(rem * frac)))
            cash += sell * tp_p
            rem -= sell
            tp_done = True
            if rem <= 0:
                return cash - qty * cost, "止盈清仓"
        peak = max(peak, h)
        pk = (peak - cost) / cost * 100
        if rem > 0 and (c > cost or (arm > 0 and pk >= arm)) and c <= peak * (1 - trail / 100):
            cash += rem * c
            return cash - qty * cost, ("止盈后移止" if tp_done else "移止")
    if rem > 0 and lot["bars"]:
        cash += rem * lot["bars"][-1][2]
    return cash - qty * cost, ("期末持有" if not tp_done else "半仓+持有")


for stop in (-3, -4, -5, -6, -7, -8, -9, -10, -12, -15):
    p = (stop, 8, 1.0, 5, 4)
    per = [sim(x, *p)[0] for x in LOTS]
    print("stop %-3d total %+7.0f dropBest %+7.0f" % (stop, sum(per), sum(sorted(per)[:-1])))
print("--- detail stop -6 vs -10")
for x in LOTS:
    a = sim(x, -6, 8, 1.0, 5, 4)
    b = sim(x, -10, 8, 1.0, 5, 4)
    if abs(a[0] - b[0]) > 5:
        print("  ", x["name"], x["date"], x["qty"], "@", x["px"], "cur %+.0f %s | stop-10 %+.0f %s" % (a[0], a[1], b[0], b[1]))
print("--- at stop -10, take variations")
for p in [(-10, 8, 1.0, 5, 4), (-10, 8, 1.0, 5, 0), (-10, 8, 1.0, 6, 0), (-10, 8, 1.0, 8, 0),
          (-10, 10, 1.0, 5, 0), (-10, 12, 1.0, 5, 0), (-10, 12, 1.0, 6, 0), (-10, 20, 1.0, 5, 0),
          (-10, 20, 0.5, 5, 0), (-10, 8, 0.5, 5, 0)]:
    per = [sim(x, *p)[0] for x in LOTS]
    print("  ", p, "%+.0f dropBest %+.0f" % (sum(per), sum(sorted(per)[:-1])))
