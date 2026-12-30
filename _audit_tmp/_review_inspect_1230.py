import json
from collections import Counter

for acc in ['us', 'cn_conservative', 'cn_aggressive']:
    d = json.load(open(f'snap/2026-12-30/raw_{acc}.json', encoding='utf-8'))
    st = d['state']
    facts = d['facts']
    rl = [r for r in st['reviewLog'] if str(r.get('reviewedAt', '')).startswith('2026-12-30')]
    print('===', acc, 'reviewedToday(facts)=', facts.get('reviewedToday'), 'records=', len(rl),
          'verdicts=', dict(Counter(r['verdict'] for r in rl)), 'uniq=', len(set(r['code'] for r in rl)))
    pr = st.get('pendingReview', [])
    print('pendingReview states:', dict(Counter(x.get('state') for x in pr)))
    exp = st.get('expiredReviews', [])
    exp_today = [e for e in exp if str(e.get('expiredAt', e.get('time', ''))).startswith('2026-12-30')]
    print('expired today:', len(exp_today), [e.get('name') for e in exp_today[:10]])
    print('config:', {k: st['config'].get(k) for k in ['stopLossPct', 'takeProfitPct', 'takeProfitSellFrac', 'trailPct', 'trailArmPct', 'reReviewPct', 'maxTotalPos', 'loseCutPct', 'maxHold', 'minBuyAmount']})
    print('history last2:', [(h.get('date'), h.get('total'), h.get('pnl')) for h in st['history'][-2:]])
    for r in rl:
        code = r['code']
        if acc == 'us' and (code in ('usVZ', 'usSHOP') or r['verdict'] != 'HOLD'):
            print(' us rl:', r['reviewedAt'], code, r['verdict'], 'PAR=', r.get('priceAtReview'), r['note'][:240])
        if acc == 'cn_conservative' and (code in ('sz300124', 'sh600570') or r['verdict'] != 'HOLD'):
            print(' cnc rl:', r['reviewedAt'], code, r['verdict'], 'PAR=', r.get('priceAtReview'), r['note'][:260])
        if acc == 'cn_aggressive' and (code in ('sh600570', 'sh603288') or r['verdict'] != 'HOLD'):
            print(' cna rl:', r['reviewedAt'], code, r['verdict'], 'PAR=', r.get('priceAtReview'), 'fill=', r.get('fillPrice'), r['note'][:260])
