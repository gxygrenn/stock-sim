import json
for a in ["us", "cn_conservative", "cn_aggressive"]:
    st = json.load(open("snap/2026-12-25/state_%s.json" % a, encoding="utf-8"))
    hs = [h for h in st["holdings"] if h.get("shares", 0) > 0]
    total = st["cash"] + sum(h["shares"] * h["price"] for h in hs)
    print("=" * 12, a, "total", round(total, 2), "cash", st["cash"], "cashPct", round(st["cash"] / total * 100, 1))
    up = down = flat = 0
    pos = neg = 0
    for h in hs:
        w = h["shares"] * h["price"] / total * 100
        pct = h.get("pct", 0)
        pnl = h.get("pnlPct", 0)
        up += pct > 0; down += pct < 0; flat += pct == 0
        pos += pnl > 0; neg += pnl < 0
        print("  %s %s sh=%s px=%s pct=%s pnlPct=%s w=%.1f%%" % (h["name"], h["code"], h["shares"], h["price"], pct, pnl, w))
    print("  up/down/flat", up, down, flat, "pos/neg", pos, neg)
