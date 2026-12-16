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
    print("history n=%d %s..%s" % (len(h), h[0]["date"], h[-1]["date"]))
    # cumulative index & account since 11-20, 12-01
    for start in ("2026-10-08", "2026-11-20", "2026-12-01"):
        sub = [d for d in h if d["date"] >= start]
        if not sub: continue
        base = h[h.index(sub[0]) - 1]["total"] if h.index(sub[0]) > 0 else s["initCapital"]
        ret = (sub[-1]["total"] / base - 1) * 100
        mret = sum(d.get("mret") or 0 for d in sub)
        print("  since %s: acct %+.2f%% vs mkt %+.2f%% (base %.0f -> %.0f)" % (start, ret, mret, base, sub[-1]["total"]))
    # daily stats Dec
    dec = [d for d in h if d["date"] >= "2026-12-01"]
    print("  Dec days %d: up %d down %d, avg day %.2f%%, worst %.0f (%s)" % (
        len(dec), sum(1 for d in dec if (d.get("dayPnl") or 0) > 0), sum(1 for d in dec if (d.get("dayPnl") or 0) < 0),
        st.mean((d.get("ret") or 0) for d in dec), min(d.get("dayPnl") or 0 for d in dec),
        min(dec, key=lambda d: d.get("dayPnl") or 0)["date"]))
    # trades
    tr = s["trades"]
    print("trades n=%d (%s .. %s) realized=%.0f" % (len(tr), tr[-1]["time"], tr[0]["time"], s["realized"]))
    dec_tr = [t for t in tr if t["time"] >= "2026-12-01"]
    buys = [t for t in dec_tr if t.get("side") == "买入"]; sells = [t for t in dec_tr if t.get("side") == "卖出"]
    print("  Dec trades: buy %d (amt %.0f) sell %d (amt %.0f)" % (len(buys), sum(t["amount"] for t in buys), len(sells), sum(t["amount"] for t in sells)))
    closed = [t for t in dec_tr if t.get("pnl") is not None]
    if closed:
        w = [t for t in closed if t["pnl"] > 0]; l = [t for t in closed if t["pnl"] <= 0]
        print("  Dec closed %d: sum %.0f | win %d avg %+.2f%% / loss %d avg %.2f%% | profit factor %.2f" % (
            len(closed), sum(t["pnl"] for t in closed), len(w), st.mean([t["pnlPct"] for t in w]) if w else 0,
            len(l), st.mean([t["pnlPct"] for t in l]) if l else 0,
            (sum(t["pnl"] for t in w) / abs(sum(t["pnl"] for t in l))) if l and sum(t["pnl"] for t in l) else 0))
    # reasons of sells
    rc = Counter()
    for t in closed:
        r = t.get("reason") or ""
        if "止损" in r: k = "止损(系统-6%/-8%)"
        elif "目标止盈" in r: k = "止盈(+8%)"
        elif "专家团SELL" in r: k = "专家团SELL"
        else: k = "其他:" + r[:12]
        rc[k] += 1
    print("  Dec sell reasons:", dict(rc))
    # realized by rule-type
    byk = defaultdict(float); bykn = Counter()
    for t in closed:
        r = t.get("reason") or ""
        k = "止损" if "止损" in r else ("止盈" if "目标止盈" in r else ("专家团SELL" if "专家团SELL" in r else "其他"))
        byk[k] += t["pnl"]; bykn[k] += 1
    print("  Dec pnl by reason:", {k: (round(v), bykn[k]) for k, v in byk.items()})
    # repeat names
    nc = Counter(t["name"] for t in dec_tr)
    print("  Dec most-traded names:", nc.most_common(8))
    # review log stats
    rl = s["reviewLog"]
    dec_rl = [r for r in rl if (r.get("reviewedAt") or "") >= "2026-12-01"]
    vc = Counter((r.get("verdict"), r.get("outcome")) for r in dec_rl)
    print("  Dec reviewLog n=%d verdicts=%s" % (len(dec_rl), dict(Counter(r.get("verdict") for r in dec_rl))))
    print("  outcomes:", dict(Counter((r.get("outcome") or "None")[:18] for r in dec_rl)))
    er = s["expiredReviews"]
    dec_er = [r for r in er if (r.get("time") or "") >= "2026-12-01"]
    print("  Dec expired n=%d states=%s" % (len(dec_er), dict(Counter(r.get("state") for r in dec_er))))
    for r in dec_er[-6:]:
        print("     ", r.get("time"), r.get("name"), r.get("direction"), r.get("state"), (r.get("why") or "")[:40])
