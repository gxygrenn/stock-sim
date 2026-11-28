import json

DATE = "2026-11-28"

for a in ["us", "cn_conservative", "cn_aggressive"]:
    s = json.load(open(f"snap/{DATE}/state_{a}.json", encoding="utf-8"))
    held = {p["code"]: p for p in s["holdings"] if p.get("shares", 0) > 0}
    pq = s.get("poolQuote") or {}

    def now_px(c):
        if c in held:
            return held[c]["price"]
        v = pq.get(c)
        return v["price"] if isinstance(v, dict) and v.get("price") else None

    tr = [t for t in s["trades"] if "2026-11-14" <= t["time"][:10] <= DATE]
    tr.sort(key=lambda t: t["time"])
    print("=" * 16, a)
    for b, lo, hi in [("W1 11-14~11-20", "2026-11-14", "2026-11-20"),
                      ("W2 11-21~11-28", "2026-11-21", DATE)]:
        sub = [t for t in tr if lo <= t["time"][:10] <= hi]
        for side in ["买入", "卖出"]:
            rows = [t for t in sub if t["side"] == side]
            if not rows:
                continue
            vals = []
            for t in rows:
                px = now_px(t["code"])
                pct = (px / t["price"] - 1) * 100 if px else None
                vals.append((t, px, pct))
            ok = [v for v in vals if v[2] is not None]
            if side == "买入":
                hit = sum(1 for v in ok if v[2] > 0)
                print(f"  {b} 买入 {len(rows)}笔 金额{sum(t['amount'] for t in rows):.0f} "
                      f"命中 {hit}/{len(ok)} 均值 {sum(v[2] for v in ok)/len(ok):+.2f}%")
            else:
                good = sum(1 for v in ok if v[2] < 0)
                print(f"  {b} 卖出 {len(rows)}笔 金额{sum(t['amount'] for t in rows):.0f} "
                      f"卖对 {good}/{len(ok)} 均值 {sum(v[2] for v in ok)/len(ok):+.2f}%")
            for t, px, pct in vals:
                p = f"{pct:+.2f}%" if pct is not None else "  NA "
                print(f"      {t['time'][:10]} {t['name']:6s} {t['qty']:>4}@{t['price']:<8} 现{px} {p} | {t.get('reason','')[:38]}")
