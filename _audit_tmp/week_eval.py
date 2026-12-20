# -*- coding: utf-8 -*-
import json, statistics, sys, os
sys.stdout.reconfigure(encoding="utf-8")
ROOT = r"C:/Users/49928/WorkBuddy/2026-09-30-19-04-40"
k = json.load(open(os.path.join(ROOT, "snap", "kline_cache.json"), encoding="utf-8"))
km = {c.lower(): c for c in k}


def bars_of(code):
    c = km.get(str(code).lower())
    if not c:
        return []
    return (k.get(c) or {}).get("bars") or []


for acc in ("us", "cn_conservative", "cn_aggressive"):
    s = json.load(open(os.path.join(ROOT, "snap", "2026-12-19", "state_%s.json" % acc), encoding="utf-8"))
    rw = [r for r in (s.get("reviewLog") or []) if str(r.get("reviewedAt", ""))[:10] >= "2026-12-12"]
    hold, buy, unable = [], [], 0
    missing = {}
    for r in rw:
        code = r.get("code", "")
        px = r.get("priceAtReview")
        b = bars_of(code)
        if not b or not px:
            unable += 1
            missing[code] = missing.get(code, 0) + 1
            continue
        lc = b[-1][2]
        ret = (lc / px - 1) * 100
        v = str(r.get("verdict")).upper()
        (buy if v == "BUY" else hold).append((ret, code, r.get("name"), r.get("reviewedAt"), px, lc, v))
    print("==", acc, "review", len(rw), "unable", unable, "missing top:", sorted(missing.items(), key=lambda x: -x[1])[:6])
    if buy:
        print(" BUY fwd to last close:", ["%s %s %+.1f%%" % (b[1], b[2], b[0]) for b in buy])
    hr = [h[0] for h in hold]
    if hr:
        print(" HOLD fwd: mean %+.2f%% median %+.2f%% | >+3%%: %d | <-3%%: %d | n=%d" % (
            sum(hr) / len(hr), statistics.median(hr), sum(1 for x in hr if x > 3),
            sum(1 for x in hr if x < -3), len(hr)))
        for t in sorted(hold, reverse=True)[:6]:
            print("   %s %s %s px %.2f -> %.2f %+.1f%%" % (t[1], t[2], t[3][:16], t[4], t[5], t[0]))
