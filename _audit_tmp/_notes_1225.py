import json, re
from collections import Counter
for a in ["us", "cn_conservative", "cn_aggressive"]:
    d = json.load(open("snap/2026-12-25/raw_%s.json" % a, encoding="utf-8"))
    rl = [r for r in d["facts"]["reviewLog"] if str(r.get("reviewedAt", "")).startswith("2026-12-25")]
    print("=" * 15, a, len(rl))
    keys = ["R45高波动禁买", "R45", "R24涨幅透支", "R41", "R24", "R19跌停不追", "R19回踩", "R39", "R21", "R35", "R26", "R11", "R10"]
    for k in keys:
        recs = [r for r in rl if k in (r.get("note") or "")]
        print("  %-10s recs=%d codes=%d" % (k, len(recs), len(set(r["code"] for r in recs))))
    print("  --- sample notes ---")
    seen = set()
    for r in rl:
        if r["verdict"] == "HOLD" and r["code"] not in seen:
            seen.add(r["code"])
            print("  *", r["name"], r["code"], r["reviewedAt"][11:], "px", r.get("priceAtReview"), "|", (r.get("note") or "")[:150].replace("\n", " "))
            if len(seen) >= 6:
                break
