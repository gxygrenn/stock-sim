import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _intraday as I

st, s = I.call('/api/state?account=us')
print(st)
cash = s.get('cash'); mv = 0
rows = []
for h in s.get('holdings', []):
    if h.get('shares', 0) > 0:
        mv += h['shares'] * h['price']
        rows.append(h)
tot = cash + mv
for h in rows:
    v = h['shares'] * h['price']
    print(h['code'], h['name'], h['shares'], 'cost', round(h['cost'], 3), 'px', h['price'], 'pct', h.get('pct'), 'peak', h.get('peak'), 'val', round(v), 'pl%', round((h['price'] / h['cost'] - 1) * 100, 2), 'wt%', round(v / tot * 100, 2))
print('cash', round(cash, 1), 'mv', round(mv, 1), 'total', round(tot, 1), 'pos%', round(mv / tot * 100, 1))
pend = s.get('pendingReview', {})
items = pend.values() if isinstance(pend, dict) else pend
for p in items:
    if not isinstance(p, dict):
        continue
    print('PEND', p.get('code'), p.get('state'), p.get('direction'), p.get('delta'), str(p.get('reason', ''))[:50], str(p.get('candidateId', ''))[:8], 'ret20', p.get('ret20'), 'pct', p.get('pct'), 'vol', p.get('volRatio'), 'px', p.get('priceAtReview'))
print('reviewed', s.get('reviewed'))
print('lastTrade', s.get('lastTrade'))
print('trades today', [(t.get('time'), t.get('side'), t.get('code'), t.get('shares'), t.get('price')) for t in s.get('trades', []) if str(t.get('time', '')) >= '2026-12-29'])
cfg = s.get('config', {})
print('cfg', {k: cfg.get(k) for k in ('ruleSetVersion', 'takeProfitPct', 'trailPct', 'trailArmPct', 'stopLossPct', 'maxHold', 'maxTotalPos', 'regimePosCap', 'sameDayBuyMax', 'buyPct', 'headroomBuffer', 'useZombieSeat')})
print('regime', s.get('regime'))
