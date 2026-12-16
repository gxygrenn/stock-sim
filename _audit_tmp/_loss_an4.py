# -*- coding: utf-8 -*-
import json, ssl, urllib.request, statistics as st, re
from collections import defaultdict, Counter
from datetime import datetime
BASE = "https://stock-sim-us.app.workbuddy.host"; SC = "6R7GBTHXQI"
CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE
def get(acc):
    req = urllib.request.Request(BASE + "/api/state?account=" + acc + "&sharecode=" + SC, headers={"User-Agent": "a/1.0"})
    with urllib.request.urlopen(req, timeout=90, context=CTX) as r:
        return json.loads(r.read().decode("utf-8", "ignore"))
def dt(s): return datetime.strptime(s[:16], "%Y-%m-%d %H:%M")
for acc in ("cn_conservative", "cn_aggressive"):
    s = get(acc); print("=" * 24, acc)
    tr = s["trades"]
    dec = [t for t in tr if t["time"] >= "2026-12-01"]
    # pair buys and sells per code FIFO-ish: track last buy time per code
    lastbuy = {}
    for t in sorted(dec, key=lambda x: x["time"]):
        if t["side"] == "买入":
            lastbuy[t["code"]] = t
        else:
            b = lastbuy.get(t["code"])
            hold = (dt(t["time"]) - dt(b["time"])).days if b else None
            r = t.get("reason") or ""
            if "止损" in r: k = "系统止损"
            elif "目标止盈" in r: k = "止盈+8%"
            elif "浮亏" in r: k = "专家团-浮亏止损"
            elif "快讯" in r: k = "专家团-快讯"
            else: k = "专家团-其他"
            print("  %s %-6s %-7s pnl%+6.0f (%+5.2f%%) hold~%s天 [%s]" % (
                t["time"][:10], (t.get("name") or "")[:6], t["code"], t["pnl"], t.get("pnlPct") or 0, hold, k))
    # how many buys happened same-day after a sell of same code (re-buy higher)
    # sell reason subcategories
    print("  Dec sell subcats:", dict(Counter(
        ("系统止损" if "止损" in (t.get("reason") or "") else "止盈" if "目标止盈" in (t.get("reason") or "") else
         "浮亏止损" if "浮亏" in (t.get("reason") or "") else "快讯" if "快讯" in (t.get("reason") or "") else "其他")
        for t in dec if t.get("pnl") is not None)))
    # cash/position over time from history? use today's config
    cfg = s.get("config", {})
    print("  config: maxTotalPos=%s buyPct=%s sellPct=%s stopLossPct=%s maxHold=%s maxPerDay=%s" % (
        cfg.get("maxTotalPos"), cfg.get("buyPct"), cfg.get("sellPct"), cfg.get("stopLossPct"), cfg.get("maxHold"), cfg.get("maxPerDay")))
    # daily review lessons summary last 8 days
    dr = s.get("dailyReviews") or []
    print("  dailyReviews n=%d last date %s" % (len(dr), dr[-1].get("date") if dr else None))
