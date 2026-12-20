# -*- coding: utf-8 -*-
import json, sys
sys.stdout.reconfigure(encoding="utf-8")
for acc in ("us", "cn_conservative", "cn_aggressive"):
    s = json.load(open("snap/2026-12-19/state_%s.json" % acc, encoding="utf-8"))
    tr = sorted(s.get("trades") or [], key=lambda x: x.get("time", ""))
    cash = float(s.get("initCapital") or 0); nf = 0
    spnl = 0.0
    for t in tr:
        amt = float(t.get("amount") or t["price"] * t["qty"]); f = float(t.get("fee") or 0)
        if "fee" not in t: nf += 1
        if t["side"] == "买入": cash -= amt + f
        else:
            cash += amt - f; spnl += float(t.get("pnl") or 0)
    hs = [h for h in s["holdings"] if h.get("shares", 0) > 0]
    mv = sum(h["price"] * h["shares"] for h in hs); unreal = mv - sum(h["cost"] * h["shares"] for h in hs)
    print(acc, "cash replay %.2f vs %.2f diff %.2f | no-fee trades %d | sum pnl %.2f vs realized %.2f | id %.2f vs total %.2f diff %.2f" % (
        cash, s["cash"], cash - s["cash"], nf, spnl, s["realized"],
        s["initCapital"] + s["realized"] + unreal, s["cash"] + mv, s["initCapital"] + s["realized"] + unreal - s["cash"] - mv))
    # age of trades: earliest trade date, latest
    print("   trades span", tr[0]["time"][:10] if tr else "-", "->", tr[-1]["time"][:10] if tr else "-", "len", len(tr))
