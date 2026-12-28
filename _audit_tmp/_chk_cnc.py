import sys
sys.path.insert(0, r"C:\Users\49928\WorkBuddy\2026-09-30-19-04-40")
import _intraday as I
import _risk as RK

_st, s = I.call("/api/state?account=cn_conservative")
s = s if (_st == 200 and isinstance(s, dict)) else {}
holds = [h for h in (s.get("holdings") or []) if (h.get("shares") or 0) > 0]
total = float(s.get("cash") or 0) + sum(float(h.get("price") or 0) * float(h.get("shares") or 0) for h in holds)
cb = RK.circuit_breaker(s)
print("total=%.0f cash=%.0f cb=%s" % (total, s.get("cash") or 0, cb.get("recommendation")))
pend = {p["code"].lower(): p for p in (s.get("pendingReview") or [])}
pool = s.get("pool") or []
if isinstance(pool, list):
    tagmap = {p["code"].lower(): (p.get("tags") or ["?"])[0] for p in pool}
else:
    tagmap = {k.lower(): (v.get("tags") or ["?"])[0] for k, v in pool.items()}
w = {}
for h in holds:
    c = h["code"].lower()
    mv = float(h.get("price") or 0) * float(h.get("shares") or 0)
    t = tagmap.get(c, "?")
    w[t] = w.get(t, 0) + mv
    print(c, h.get("name"), "shares", h.get("shares"), "cost", h.get("cost"), "price", h.get("price"), "tag", t, "mvPct=%.2f" % (mv / total * 100))
print("industry weights", {k: round(v / total * 100, 2) for k, v in w.items()})
for code in ("sz000568", "sh600570", "sh600809"):
    p = pend.get(code) or {}
    print(code, "reason=", repr(p.get("reason")), "delta=", p.get("delta"), "cid=", p.get("candidateId"), "verdict=", p.get("verdict"), "veto=", p.get("veto"))
t = I._tech("sz000568")
cap = I._buy_cap(s)
it = {"code": "sz000568", "verdict": "BUY", "action": "buy", "note": "R1", "metrics": {"delta": 3.9}}
print("buy_gate sz000568:", I._buy_gate(it, s, pend.get("sz000568"), t, cap, cb, {h["code"].lower(): h for h in holds}, total))
print("tech sz000568 comps=", t.get("comps"), "ret20=", t.get("ret20"), "pct=", t.get("pct"), "vr=", t.get("volRatio"), "atr=", t.get("atrPct"))
