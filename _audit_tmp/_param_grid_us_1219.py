# -*- coding: utf-8 -*-
import json, sys
sys.stdout.reconfigure(encoding="utf-8")
ROOT = r"C:\Users\49928\WorkBuddy\2026-09-30-19-04-40"
KLC = json.load(open(ROOT + r"\_audit_tmp\kl_cache_us_1219.json"))
s = json.load(open(ROOT + r"\_audit_tmp\state_us_1219.json", encoding="utf-8"))
START = "2026-11-17"
LOTS = []
for t in sorted(s["trades"], key=lambda x: x["time"]):
    if t["side"] != "买入" or t["time"][:10] < START:
        continue
    code = t["code"]
    if code not in KLC:
        continue
    bars = [tuple(b) for b in KLC[code] if b[0] >= t["time"][:10]]
    if not bars:
        continue
    LOTS.append({"code": code, "name": t["name"], "date": t["time"][:10],
                 "qty": int(t["qty"]), "px": float(t["price"]), "bars": bars})
print("lots", len(LOTS))
for l in LOTS:
    print("  ", l["date"], l["name"], l["qty"], "@", l["px"], "bars", len(l["bars"]), l["bars"][-1][0])


def sim(lot, stop, take, frac, trail, arm):
    cost, qty = lot["px"], lot["qty"]
    rem, cash, peak, tp_done = float(qty), 0.0, cost, False
    stop_p, tp_p = cost * (1 + stop / 100.0), cost * (1 + take / 100.0)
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
        peak_pnl = (peak - cost) / cost * 100.0
        if rem > 0 and (c > cost or (arm > 0 and peak_pnl >= arm)) and c <= peak * (1 - trail / 100.0):
            cash += rem * c
            return cash - qty * cost, ("止盈后移止" if tp_done else "移止")
    if rem > 0 and lot["bars"]:
        cash += rem * lot["bars"][-1][2]
    return cash - qty * cost, ("期末持有" if not tp_done else "半仓+持有")


def total(p, lots=None):
    return sum(sim(x, *p)[0] for x in (lots or LOTS))


cur = (-6, 8, 1.0, 5, 4)
print("CUR %+.0f" % total(cur), [(x["name"], x["date"], round(sim(x, *cur)[0])) for x in LOTS])
rows = []
for stop in (-4, -5, -6, -8, -10):
    for take in (6, 8, 10, 12, 15, 20):
        for frac in (0.5, 1.0):
            for trail in (4, 5, 6, 8):
                for arm in (0, 3, 4, 5):
                    rows.append((total((stop, take, frac, trail, arm)), (stop, take, frac, trail, arm)))
rows.sort(reverse=True)
print("TOP15")
for sc, p in rows[:15]:
    print("  %+7.0f %s" % (sc, p))
print("stop=-6 grid by take (frac/trail/arm all combos):")
for take in (8, 10, 12, 15, 20):
    vals = [total((-6, take, f, tr, a)) for f in (0.5, 1.0) for tr in (4, 5, 6, 8) for a in (0, 3, 4, 5)]
    print("  take %-3d max %+6.0f mean %+6.0f min %+6.0f" % (take, max(vals), sum(vals) / len(vals), min(vals)))
mid = LOTS[len(LOTS) // 2]["date"]
print("mid", mid)
for sc, p in rows[:10]:
    per = [(x["name"], round(sim(x, *p)[0])) for x in LOTS]
    best = max(per, key=lambda z: z[1])
    ex = sum(z[1] for z in per if z[0] != best[0])
    h1 = sum(sim(x, *p)[0] for x in LOTS if x["date"] < mid)
    h2 = sum(sim(x, *p)[0] for x in LOTS if x["date"] >= mid)
    print("  %s %+7.0f | dropBest(%s %+d)->%+7.0f | h1 %+6.0f h2 %+6.0f" % (p, sc, best[0], best[1], ex, h1, h2))
per = [(x["name"], round(sim(x, *cur)[0])) for x in LOTS]
best = max(per, key=lambda z: z[1])
print("CUR %+7.0f | dropBest(%s %+d)->%+7.0f | h1 %+6.0f h2 %+6.0f" % (
    sum(z[1] for z in per), best[0], best[1], sum(z[1] for z in per if z[0] != best[0]),
    sum(sim(x, *cur)[0] for x in LOTS if x["date"] < mid),
    sum(sim(x, *cur)[0] for x in LOTS if x["date"] >= mid)))
