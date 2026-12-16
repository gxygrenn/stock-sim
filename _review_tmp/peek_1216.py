# -*- coding: utf-8 -*-
import sys, json
sys.path.insert(0, r"C:/Users/49928/WorkBuddy/2026-09-30-19-04-40")
import _intraday as I

for acc in ["cn_conservative", "cn_aggressive"]:
    st, s = I.call("/api/state?account=%s" % acc)
    print("====", acc, st)
    pends = s.get("pendingReview") or []
    for p in pends:
        if (p.get("state") or "waiting") != "waiting":
            continue
        keys = ("code", "name", "delta", "direction", "forced", "kind", "type", "state",
                "priceAtReview", "addedAt", "verdict", "confidence", "qtyMode", "exempt")
        print("PEND", json.dumps({k: p.get(k) for k in keys if p.get(k) is not None}, ensure_ascii=False))
        for k in ("votes", "reason", "brief", "signals", "sigDetail", "initialView", "initial",
                  "note", "veto", "metrics", "detail", "why"):
            if p.get(k):
                print("   ", k, "=", str(p.get(k))[:600])
    hold = [h for h in (s.get("holdings") or []) if (h.get("shares") or 0) > 0]
    tot = s.get("cash", 0) + sum((h.get("price") or 0) * (h.get("shares") or 0) for h in hold)
    print("HOLDINGS total=%.0f cash=%.0f" % (tot, s.get("cash", 0)))
    for h in hold:
        pnl = ((h.get("price") / h.get("cost") - 1) * 100) if h.get("cost") else 0
        w = (h.get("price") * h.get("shares")) / tot * 100
        print("  H", h.get("code"), h.get("name"), "sh", h.get("shares"), "cost", h.get("cost"),
              "price", h.get("price"), "pct", h.get("pct"), "pnl%%=%.2f" % pnl, "w=%.1f%%" % w,
              "extra", {k: h.get(k) for k in ("peak", "preClose", "buySess") if k in h})
    codes = set(p.get("code") for p in pends)
    print("  recent trades:")
    for t in (s.get("trades") or []):
        if (t.get("time") or "")[:10] >= "2026-12-01" or t.get("code") in codes:
            print("   T", t.get("time"), t.get("side"), t.get("code"), t.get("name"), t.get("shares"),
                  t.get("price"), "pnl", t.get("pnl"), "reason", str(t.get("reason"))[:80])
    print("  lastTrade:", {k: v for k, v in (s.get("lastTrade") or {}).items() if k in codes})
    print("  sameDayBuy:", s.get("sameDayBuy"))
