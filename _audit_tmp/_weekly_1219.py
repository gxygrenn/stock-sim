# -*- coding: utf-8 -*-
import json, sys
sys.stdout.reconfigure(encoding="utf-8")
ROOT = r"C:\Users\49928\WorkBuddy\2026-09-30-19-04-40"
START = "2026-12-14"
END = "2026-12-20"
out = {}
for acc in ("us", "cn_conservative", "cn_aggressive"):
    d = json.load(open(ROOT + r"\snap\2026-12-19\raw_%s.json" % acc, encoding="utf-8"))
    s, f = d["state"], d["facts"]
    pq = s.get("poolQuote") or {}
    holds = [h for h in s["holdings"] if h.get("shares", 0) > 0]
    hpx = {h["code"]: h["price"] for h in holds}
    tr = [t for t in s["trades"] if START <= t["time"][:10] < END]
    tr = sorted(tr, key=lambda x: x["time"])
    print("=" * 20, acc, "trades", len(tr))
    buys, sells = [], []
    for t in tr:
        code = t["code"]
        px_now = hpx.get(code) or (pq.get(code) or {}).get("price")
        if t["side"] == "买入":
            ret = (px_now / t["price"] - 1) * 100 if px_now else None
            buys.append((t["name"], t["time"][:16], t["qty"], t["price"], px_now, ret, t["reason"][:40]))
        else:
            ret = (px_now / t["price"] - 1) * 100 if px_now else None
            sells.append((t["name"], t["time"][:16], t["qty"], t["price"], px_now, ret, round(t.get("pnl", 0), 2), t.get("pnlPct"), t["reason"][:45]))
    print("BUYS:")
    for b in buys:
        print("  ", b[0], b[1], b[2], "@", b[3], "now", b[4], "ret %.2f%%" % b[5] if b[5] is not None else "", b[6])
    print("SELLS:")
    for x in sells:
        print("  ", x[0], x[1], x[2], "@", x[3], "now", x[4], "after %.2f%%" % x[5] if x[5] is not None else "", "pnl", x[6], x[7], x[8])
    hist = {h["date"]: h for h in s["history"]}
    print("hist 12-11:", hist.get("2026-12-11"))
    print("hist last:", s["history"][-1], "snap total?", "realized", round(s["realized"], 2))
    print("expert buys:", sum(1 for b in buys if "专家团BUY" in b[6]), "expert sells:", sum(1 for x in sells if "专家团SELL" in x[8] or "承诺复核" in x[8]))
    # reviewLog window stats
    rl = [r for r in f["reviewLog"] if START <= r["reviewedAt"][:10] < END + "T"]
    from collections import Counter
    rlw = [r for r in rl if START <= r["reviewedAt"][:10]]
    print("reviewLog window", len(rlw), Counter(r["verdict"] for r in rlw), "codes", len(set(r["code"] for r in rlw)))
