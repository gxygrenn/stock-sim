# -*- coding: utf-8 -*-
import json, glob, sys
sys.stdout.reconfigure(encoding="utf-8")
for acc in ("us", "cn_conservative", "cn_aggressive"):
    s = json.load(open("snap/2026-12-19/state_%s.json" % acc, encoding="utf-8"))
    hs = [h for h in s["holdings"] if h.get("shares", 0) > 0]
    mv = sum(h["price"] * h["shares"] for h in hs)
    unreal = mv - sum(h["cost"] * h["shares"] for h in hs)
    print(acc, "trades", len(s.get("trades") or []), "cash", round(s["cash"], 2), "mv", round(mv, 2),
          "total", round(s["cash"] + mv, 2), "init", s["initCapital"], "realized", round(s["realized"], 2),
          "fees", round(s["fees"], 2), "unreal", round(unreal, 2),
          "check", round(s["initCapital"] + s["realized"] - s["fees"] + unreal, 2))
    print("  pending", len(s.get("pendingReview") or []), "reviewLog", len(s.get("reviewLog") or []),
          "expired", len(s.get("expiredReviews") or []))
    if s.get("pendingReview"):
        print("  pend0", json.dumps(s["pendingReview"][0], ensure_ascii=False)[:700])
    p = (s.get("pool") or [])[:1]
    if p:
        print("  pool0", json.dumps(p[0], ensure_ascii=False)[:300])
best = None
for f in sorted(glob.glob("snap/*/state_*.json"))[-200:]:
    try:
        s = json.load(open(f, encoding="utf-8"))
    except Exception:
        continue
    for p in (s.get("pendingReview") or []):
        if (p.get("state") or "waiting") == "waiting" and p.get("direction") == "买入":
            best = (f, p)
            break
    if best:
        break
print("waiting sample:", best[0] if best else None)
if best:
    print(json.dumps(best[1], ensure_ascii=False)[:1200])
