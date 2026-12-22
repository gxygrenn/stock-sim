import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _intraday as I
st, s = I.call('/api/state?account=us')
print("status", st)
print("keys", list(s.keys())[:60])
cfg = s.get('config', {})
for k in ['takeProfitPct','trailPct','trailArmPct','takeProfitSellFrac','stopLossPct','reReviewPct','maxHold','maxPosPct','maxTotalPos','regimePosCap','buyPct','minBuyAmount','sameDayBuyMax','headroomBuffer','zombiePosPct','zombieIdleDays']:
    print('cfg', k, cfg.get(k))
print('regime', s.get('regime'), 'cash', s.get('cash'), 'totalAssets', s.get('totalAssets'))
print('--- holdings')
for h in s.get('holdings', []):
    if h.get('shares',0)>0:
        print({k:h.get(k) for k in ['code','name','shares','cost','price','preClose','pct','peak','buySess','tags','industry'] if k in h})
pool = s.get('pool') or {}
print('--- pool tag samples')
if isinstance(pool, dict):
    for c in ['usTME','usVZ','usAVGO','usCMCSA','usSHOP','usNET']:
        e = pool.get(c)
        if e: print(c, {k:e.get(k) for k in ['name','tags','delta','score','sigScore','pct','ret20','volRatio'] if k in e})
else:
    print(type(pool), len(pool))
print('--- pendingReview')
pr = s.get('pendingReview') or {}
print(type(pr), (list(pr.keys())[:20] if isinstance(pr,dict) else len(pr)))
items = pr.values() if isinstance(pr,dict) else pr
for it in items:
    if isinstance(it, dict):
        print({k:it.get(k) for k in ['code','name','direction','delta','reason','addedAt','forced','price','priceAtReview','source'] if k in it})
print('--- lastTrade selected')
lt = s.get('lastTrade') or {}
for k,v in lt.items():
    if k in ['usTME','usVZ','usAVGO','usCMCSA','usSHOP','usNET']:
        print(k, v)
print('--- trades recent')
tr = s.get('trades') or s.get('tradeLog') or []
print(type(tr), len(tr))
if isinstance(tr, list):
    for t in tr[-15:]:
        print(json.dumps(t, ensure_ascii=False)[:400])
print('--- reviewLog recent')
rl = s.get('reviewLog') or s.get('reviewLogs') or []
print(type(rl), len(rl))
if isinstance(rl, list):
    for r in rl[-20:]:
        print(json.dumps(r, ensure_ascii=False)[:400])
elif isinstance(rl, dict):
    print(list(rl.keys())[:20])
print('--- recheck', s.get('recheck'))
print('--- reviewed keys', list((s.get('reviewed') or {}).items())[:20])
