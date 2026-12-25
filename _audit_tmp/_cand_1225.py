import json
cands = {
 "us": [("Coinbase", "2026-12-18 01:41"), ("Shopify", "2026-12-18 01:41")],
 "cn_conservative": [("东信和平", "2026-12-22 09:56"), ("铁流股份", "2026-12-18 09:49"), ("峨眉山Ａ", "2026-12-22 09:56"), ("新疆火炬", "2026-12-21 11:02"), ("双环传动", "2026-12-18 09:49"), ("恒工精密", "2026-12-18 10:44"), ("宇信科技", "2026-12-22 09:58"), ("雷赛智能", "2026-12-18 14:59"), ("豪能股份", "2026-12-18 14:59"), ("恒生电子", "2026-12-18 14:59"), ("华翔股份", "2026-12-18 10:44"), ("海洋王", "2026-12-18 09:49")],
 "cn_aggressive": [("铁流股份", "2026-12-18 09:49"), ("峨眉山Ａ", "2026-12-22 09:57"), ("宇信科技", "2026-12-23 10:10"), ("扬州金泉", "2026-12-18 10:44"), ("新疆火炬", "2026-12-18 09:49"), ("东信和平", "2026-12-18 14:49"), ("英洛华", "2026-12-23 10:10"), ("双环传动", "2026-12-18 09:49"), ("雷赛智能", "2026-12-18 14:59"), ("豪能股份", "2026-12-18 14:59"), ("恒生电子", "2026-12-18 13:38")],
}
for a, lst in cands.items():
    d = json.load(open("snap/2026-12-25/raw_%s.json" % a, encoding="utf-8"))
    rl = d["facts"]["reviewLog"]
    print("=" * 18, a)
    for nm, ts in lst:
        hits = [r for r in rl if r["name"] == nm and str(r.get("reviewedAt", "")).startswith(ts[:16])]
        if not hits:
            hits = [r for r in rl if r["name"] == nm and str(r.get("reviewedAt", "")).startswith(ts[:13])]
        r = hits[0] if hits else None
        if r:
            print("- %s | %s | %s | %s | px %s | note: %s" % (nm, r["code"], r["reviewedAt"], r["verdict"], r.get("priceAtReview"), (r.get("note") or "")[:300]))
        else:
            print("- %s | ts %s NOT FOUND" % (nm, ts))
