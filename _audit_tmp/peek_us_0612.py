import json, urllib.request

BASE = 'https://stock-sim-us.app.workbuddy.host'
SC = 'sharecode=6R7GBTHXQI'


def g(p):
    u = BASE + p + ('&' if '?' in p else '?') + SC
    return json.load(urllib.request.urlopen(u, timeout=60))


s = g('/api/state?account=us')
st = s.get('state', s)
h = [x for x in st['holdings'] if x.get('shares', 0) > 0]
cash = st['cash']
mv = sum(x['shares'] * x['price'] for x in h)
tot = cash + mv
print('cash %.2f mv %.2f tot %.2f pos%% %.1f n %d' % (cash, mv, tot, mv / tot * 100, len(h)))
for x in h:
    cum = (x['price'] / x['cost'] - 1) * 100
    print('%-8s %-12s sh %-5d cost %8.3f px %8.3f pct %+6.2f cum %+6.2f peak %s w%% %.1f' % (
        x['code'], (x.get('name') or '')[:12], x['shares'], x['cost'], x['price'],
        x.get('pct', 0), cum, x.get('peak'), x['shares'] * x['price'] / tot * 100))
print('--- sectors')
print(json.dumps(st.get('sectors'), ensure_ascii=False)[:600])
tr = sorted(st['trades'], key=lambda t: t['time'])
print('--- trades tail10')
for t in tr[-10:]:
    print(t['time'], t['side'], (t.get('name') or '')[:10], t['code'], t['price'], t['qty'], t['amount'], round(t.get('pnl', 0) or 0, 1), str(t.get('reason', ''))[:50])
print('--- CSCO/TME sell records')
for t in tr:
    if t['code'] in ('usCSCO', 'usTME') and t['side'] != '买入':
        print(t['time'], t['side'], t['code'], t['price'], t['qty'], round(t.get('pnl', 0) or 0, 1), str(t.get('reason', ''))[:70])
print('--- pendingReview')
for p in st['pendingReview']:
    print(json.dumps(p, ensure_ascii=False)[:420])
print('--- reviewLog tail')
for r in (st.get('reviewLog') or [])[-6:]:
    print(json.dumps(r, ensure_ascii=False)[:300])
print('--- cfg keys of interest')
c = st['config']
for k in ('buyPct', 'maxHold', 'maxTotalPos', 'regimePosCap', 'maxPosPct', 'minBuyAmount', 'sameDayBuyMax', 'stopLossPct', 'reReviewPct', 'takeProfitPct', 'trailPct'):
    print(k, c.get(k))
print('idx', json.dumps(st.get('idx'), ensure_ascii=False)[:300])
