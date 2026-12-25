import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _intraday as I
st, s = I.call('/api/state?account=us')
c = s.get('config', {})
hold = [h for h in s.get('holdings', []) if (h.get('shares') or 0) > 0]
cash = s.get('cash', 0)
mv = sum((h.get('price') or 0) * (h.get('shares') or 0) for h in hold)
tot = cash + mv
print('cash %.0f mv %.0f total %.0f' % (cash, mv, tot))
for h in hold:
    w = (h.get('price') or 0) * (h.get('shares') or 0) / tot * 100
    print('  HOLD %-8s %-10s sh=%s px=%s cost=%s pnl=%+.2f%% pct=%s w=%.1f%%' % (
        h.get('code'), h.get('name'), h.get('shares'), h.get('price'), h.get('cost'),
        ((h.get('price') or 0) / (h.get('cost') or 1) - 1) * 100, h.get('pct'), w))
pr = s.get('pendingReview') or []
if isinstance(pr, dict):
    pr = pr.get('items') or []
print('pending n=', len(pr))
for it in pr:
    print('  WAIT', it.get('code'), 'dir=', it.get('direction'), 'delta=', it.get('delta'),
          'reason=', (it.get('reason') or '')[:220])
pool = s.get('pool') or {}
items = pool.get('items') if isinstance(pool, dict) else pool
if isinstance(items, dict):
    items = list(items.values())
for it in (items or []):
    if it.get('code') in ('usUPS', 'usNET', 'usHON', 'usGE', 'usMETA', 'usRTX'):
        print('  POOL', it.get('code'), it.get('name'), it.get('tags'))
print('trades recent:')
for t in (s.get('trades') or [])[-14:]:
    print('  ', t.get('time'), t.get('side'), t.get('code'), t.get('shares'), t.get('price'), (t.get('reason') or '')[:50])
keys = ['buyPct', 'maxTotalPos', 'regimePosCap', 'minBuyAmount', 'maxHold', 'maxPosPct', 'takeProfitPct',
        'trailPct', 'stopLossPct', 'reReviewPct', 'useRegime', 'regime', 'sameDayBuyMax', 'takeProfitSellFrac', 'trailArmPct']
print('cfg:', {k: c.get(k) for k in keys})
print('lastTrade:', {k: v for k, v in (s.get('lastTrade') or {}).items() if 'us' in k.lower()})
