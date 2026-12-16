# -*- coding: utf-8 -*-
import json, ssl, urllib.request, statistics as st
from collections import defaultdict
BASE = "https://stock-sim-us.app.workbuddy.host"; SC = "6R7GBTHXQI"
CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE
def get(acc):
    req = urllib.request.Request(BASE + "/api/state?account=" + acc + "&sharecode=" + SC, headers={"User-Agent": "a/1.0"})
    with urllib.request.urlopen(req, timeout=90, context=CTX) as r:
        return json.loads(r.read().decode("utf-8", "ignore"))
for acc in ("cn_conservative", "cn_aggressive"):
    s = get(acc); print("=" * 20, acc)
    tr = s["trades"]
    print("trades n=", len(tr), "first", tr[0]["time"], "last", tr[-1]["time"])
    print("sample sell:", json.dumps([t for t in tr if t.get("pnl") is not None][0], ensure_ascii=False))
    closed = [t for t in tr if t.get("pnl") is not None]
    print("closed n=", len(closed), "sum pnl %.0f" % sum(t["pnl"] for t in closed),
          "wins", sum(1 for t in closed if t["pnl"] > 0), "loss", sum(1 for t in closed if t["pnl"] <= 0))
    wins = [t for t in closed if t["pnl"] > 0]; loss = [t for t in closed if t["pnl"] <= 0]
    if wins: print("  avg win %.0f (%.2f%%) max %+.0f" % (st.mean(t["pnl"] for t in wins), st.mean(t.get("pnlPct") or 0 for t in wins), max(t["pnl"] for t in wins)))
    if loss: print("  avg loss %.0f (%.2f%%) worst %+.0f" % (st.mean(t["pnl"] for t in loss), st.mean(t.get("pnlPct") or 0 for t in loss), min(t["pnl"] for t in loss)))
    mon = defaultdict(lambda: [0, 0, 0])
    for t in closed:
        m = t["time"][:7]; mon[m][0] += t["pnl"]; mon[m][1] += 1; mon[m][2] += 1 if t["pnl"] > 0 else 0
    print("  monthly closed pnl/count/wins:", {k: [round(v[0]), v[1], v[2]] for k, v in sorted(mon.items())})
    print("  --- trades since 2026-12-01 ---")
    for t in tr:
        if t["time"] >= "2026-12-01":
            print("   %s %-4s %-6s %-7s qty%-5s px%-8.2f pnl%-8s pct%-7s reason=%s" % (
                t["time"][:16], t.get("side"), (t.get("name") or "")[:6], t.get("code"), t.get("qty"),
                t.get("price") or 0,
                ("%.0f" % t["pnl"]) if t.get("pnl") is not None else "-",
                ("%.2f" % (t.get("pnlPct") or 0)) if t.get("pnl") is not None else "-",
                (t.get("reason") or "")[:36]))
    print("  --- top 8 worst closed ---")
    for t in sorted(closed, key=lambda x: x["pnl"])[:8]:
        print("   %s %-6s %-7s pnl%-8.0f pct%-7s cost%-8.2f px%-8.2f %s" % (
            t["time"][:10], (t.get("name") or "")[:6], t.get("code"), t["pnl"],
            ("%.2f" % (t.get("pnlPct") or 0)), t.get("costPrice") or 0, t.get("price") or 0,
            (t.get("reason") or "")[:30]))
