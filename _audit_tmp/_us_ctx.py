# -*- coding: utf-8 -*-
import sys, json, datetime
sys.path.insert(0, ".")
import _intraday as I

st, s = I.call("/api/state?account=us")
if st != 200:
    print("state fail", st); sys.exit(1)
hs = s.get("holdings") or []
cash = s.get("cash", 0); total = s.get("totalAssets") or s.get("total") or 0
mv = sum((h.get("price") or 0) * (h.get("shares") or 0) for h in hs if (h.get("shares") or 0) > 0)
if not total:
    total = cash + mv
print("cash %.1f  mv %.1f  total %.1f  posPct %.2f%%  n=%d" % (cash, mv, total, mv/total*100 if total else 0, len([h for h in hs if (h.get("shares") or 0)>0])))
print("-- holdings (shares>0)")
for h in hs:
    sh = h.get("shares") or 0
    if sh <= 0: continue
    px = h.get("price") or 0; cost = h.get("cost") or 0; peak = h.get("peak")
    pnl = (px/cost-1)*100 if cost else 0
    pk = ((peak/cost-1)*100 if (peak and cost) else None)
    w = px*sh/total*100 if total else 0
    print("%-8s %-10s sh=%-5d cost=%.2f px=%.2f 累%+.2f%% 日%+.2f%% 峰%+.2f%% 权重%.1f%%" % (
        h.get("code"), h.get("name"), sh, cost, px, pnl, (h.get("pct") or 0),
        (pk if pk is not None else -999), w))
print("-- trades last 30d for candidates")
codes = {"usTSLA","usIBM","usNET","usDIS","usTMUS","usPEP","usTGT"}
for t in (s.get("trades") or []):
    c = t.get("code") or t.get("symbol")
    if c in codes:
        print(t.get("time"), c, t.get("side"), t.get("shares"), "@", t.get("price"), (t.get("reason") or "")[:40], "pnl%", t.get("pnlPct"))
print("-- trades today(all)")
td = datetime.datetime.now().strftime("%Y-%m-%d")
n=0
for t in (s.get("trades") or []):
    if str(t.get("time","")).startswith(td):
        print(t.get("time"), t.get("code"), t.get("side"), t.get("shares"), "@", t.get("price"), (t.get("reason") or "")[:30]); n+=1
print("today trades:", n)
print("lastTrade candidates:", {k:v for k,v in (s.get("lastTrade") or {}).items() if k in codes})
