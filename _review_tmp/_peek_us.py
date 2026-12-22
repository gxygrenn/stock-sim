# -*- coding: utf-8 -*-
import json, sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _intraday as I
st, s = I.call('/api/state?account=us')
print('status', st)
pend = s.get('pendingReview') or []
print('pending', len(pend))
for p in pend:
    print('---', p.get('code'), p.get('name'), p.get('direction'), 'delta', p.get('delta'), 'state', p.get('state'), 'queued', p.get('queuedAt'), 'cid', p.get('candidateId'), 'zombie', p.get('zombie'))
    print('   reason:', str(p.get('reason') or '')[:300])
    c = p.get('council') or {}
    print('   council:', json.dumps(c, ensure_ascii=False)[:700])
    for k in ('price', 'priceAtReview', 'ret20', 'pct', 'volRatio'):
        if k in p:
            print('   ', k, p.get(k))
print('=== holdings')
for h in s.get('holdings') or []:
    if (h.get('shares') or 0) > 0:
        print({k: h.get(k) for k in ('code', 'name', 'shares', 'cost', 'price', 'pct', 'peak', 'buySess', 'peakSess')})
print('cash', s.get('cash'))
lt = s.get('lastTrade') or {}
print('lastTrade', json.dumps({k: v for k, v in lt.items() if 'us' in k.lower()}, ensure_ascii=False)[:500])
print('trades last 8:')
for t in (s.get('trades') or [])[-8:]:
    print('  ', t)
print('config', {k: s.get('config', {}).get(k) for k in ('takeProfitPct', 'trailPct', 'stopLossPct', 'reReviewPct', 'maxHold', 'sameDayBuyMax', 'buyPct', 'maxTotalPos', 'minBuyAmount', 'headroomBuffer', 'takeProfitSellFrac', 'trailArmPct')})
print('regime', s.get('regime'))
