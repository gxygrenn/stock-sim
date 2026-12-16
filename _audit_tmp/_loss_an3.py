# -*- coding: utf-8 -*-
import json, ssl, urllib.request, statistics as st
from collections import defaultdict, Counter
BASE = "https://stock-sim-us.app.workbuddy.host"; SC = "6R7GBTHXQI"
CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE
def get(acc):
    req = urllib.request.Request(BASE + "/api/state?account=" + acc + "&sharecode=" + SC, headers={"User-Agent": "a/1.0"})
    with urllib.request.urlopen(req, timeout=90, context=CTX) as r:
        return json.loads(r.read().decode("utf-8", "ignore"))
for acc in ("cn_conservative", "cn_aggressive"):
    s = get(acc); print("=" * 24, acc)
    h = s["history"]
    # month-end cumulative ret & mret
    seen = {}
    for d in h: seen[d["date"][:7]] = d
    prev_r = prev_m = 0.0
    for m in sorted(seen):
        d = seen[m]
        print("  %s: ret %+.2f%% (month %+.2fpp) | mkt %+.2f%% (month %+.2fpp) | total %.0f" % (
            m, d["ret"], d["ret"] - prev_r, d["mret"], d["mret"] - prev_m, d["total"]))
        prev_r, prev_m = d["ret"], d["mret"]
    # Dec BUY reviews
    rl = s["reviewLog"]
    print("  --- Dec BUY verdicts ---")
    for r in rl:
        if (r.get("reviewedAt") or "") >= "2026-12-01" and r.get("verdict") == "BUY":
            print("   %s %-6s %-7s conf%s px%s fill%s outcome=%s" % (
                r["reviewedAt"][:16], (r.get("name") or "")[:6], r.get("code"), r.get("confidence"),
                r.get("priceAtReview"), r.get("fillPrice"), (r.get("outcome") or "")[:12]))
            print("      note:", (r.get("note") or "")[:150])
    # holdings unrealized
    hold = [x for x in s["holdings"] if (x.get("shares") or 0) > 0]
    up = sum((x["price"] / x["cost"] - 1) * x["shares"] * x["cost"] for x in hold)
    print("  holdings %d, unrealized %.0f, cash %.0f (%.0f%% of total)" % (
        len(hold), up, s["cash"], s["cash"] / (s["cash"] + sum(x["shares"] * x["price"] for x in hold)) * 100))
    # signalLedger outcomes summary for BUY decisions
    sl = s["signalLedger"]
    buys = [x for x in sl if x.get("direction") == "买入" or x.get("action") == "BUY"]
    print("  signalLedger n=%d (BUY %d), sample keys=%s" % (len(sl), len(buys), list(sl[0].keys())))
    if buys:
        print("   sample BUY:", json.dumps({k: buys[-1].get(k) for k in ("code", "name", "verdict", "status", "outcomes", "reviewedAt")}, ensure_ascii=False)[:300])
