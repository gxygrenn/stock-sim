import json
import _intraday as I

for acct in ['cn_conservative', 'cn_aggressive']:
    st, s = I.call('/api/state?account=' + acct)
    print('=====', acct, 'status', st)
    cfg = s.get('config', {})
    print(' cfg:', {k: cfg.get(k) for k in ['stopLossPct', 'reReviewPct', 'takeProfitPct', 'trailPct', 'maxHold', 'maxTotalPos', 'regimePosCap', 'sameDayBuyMax', 'minBuyAmount', 'sellPct', 'buyPct', 'losingStreakCooldown', 'losingStreakCooldownH', 'losingStreakN']})
    print(' cooldown-ish cfg:', {k: v for k, v in cfg.items() if 'cool' in k.lower() or 'streak' in k.lower() or 'lose' in k.lower()})
    cash = s.get('cash')
    hols = s.get('holdings', [])
    tot = cash + sum(p.get('shares', 0) * p.get('price', 0) for p in hols)
    print(' cash', round(cash, 2), 'total', round(tot, 2), 'regime', s.get('regime'))
    for p in hols:
        if p.get('shares', 0) > 0:
            w = p['shares'] * p['price'] / tot * 100
            print('  POS', p.get('code'), p.get('name'), 'sh', p['shares'], 'cost', p.get('cost'), 'px', p.get('price'),
                  'pct', p.get('pct'), 'pnl%', round((p['price'] / p['cost'] - 1) * 100, 2), 'w%', round(w, 2),
                  'keys', list(p.keys()))
    pr = s.get('pendingReview', [])
    print(' pending', len(pr))
    for e in pr:
        print('  PEND', json.dumps(e, ensure_ascii=False)[:900])
    print(' lastTrade:', json.dumps(s.get('lastTrade', {}), ensure_ascii=False)[:800])
    tr = [t for t in (s.get('trades') or []) if str(t.get('time', '')).startswith('2026-12-15')]
    print(' today trades:', json.dumps(tr, ensure_ascii=False)[:800])
