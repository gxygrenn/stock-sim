import json, os
from collections import Counter

t = open('_intraday_prompt.md', encoding='utf-8').read()
import re
nums = sorted(set(int(x[1:]) for x in re.findall(r'R\d+', t)))
print('unique R refs max:', max(nums), 'count distinct:', len(nums), 'missing up to max:', [i for i in range(1, max(nums)+1) if i not in nums])
for line in t.splitlines():
    if re.match(r'^.*R(4[0-9]|3[89])[：:]', line) or line.startswith('- **R4') or line.startswith('**R4'):
        print('R line:', line[:180])
print('--- param_changes tail ---')
if os.path.exists('_param_changes.log'):
    print('\n'.join(open('_param_changes.log', encoding='utf-8').read().splitlines()[-20:]))

for acct in ['us', 'cn_conservative', 'cn_aggressive']:
    d = json.load(open(f'snap/2027-01-01/raw_{acct}.json', encoding='utf-8'))
    st = d.get('state', d)
    rl = st.get('reviewLog', [])
    today = [r for r in rl if str(r.get('reviewedAt', '')).startswith('2027-01-01')]
    dec31 = [r for r in rl if str(r.get('reviewedAt', '')).startswith('2026-12-31')]
    print('\n===', acct, 'top keys:', list(d.keys())[:15])
    print('history tail:', [(h.get('date'), h.get('total'), h.get('pnl')) for h in st.get('history', [])[-5:]])
    print('todayPnl:', st.get('todayPnl'), 'facts todayPnl:', json.load(open(f'snap/2027-01-01/facts_{acct}.json', encoding='utf-8')).get('todayPnl'))
    print('today reviewLog:', len(today), Counter(r.get('verdict') for r in today), 'uniq', len(set(r.get('code') for r in today)))
    print('dec31 reviewLog:', len(dec31), Counter(r.get('verdict') for r in dec31), 'uniq', len(set(r.get('code') for r in dec31)))
    f = json.load(open(f'snap/2027-01-01/facts_{acct}.json', encoding='utf-8'))
    print('facts keys:', list(f.keys()))
    print('reviewedToday:', f.get('reviewedToday'))
    cfg = st.get('config', {})
    print('config keys count:', len(cfg))
    print('config subset:', {k: cfg.get(k) for k in ['stopLossPct','takeProfitPct','takeProfitSellFrac','trailPct','trailArmPct','reReviewPct','maxTotalPos','loseCutPct','minBuyAmount','buyPct','maxHold','sameDayBuyMax','reviewTTLHours']})
    for p in st.get('pendingReview', []):
        c = p.get('council') or {}
        print(' pending:', p.get('code'), p.get('name'), p.get('direction'), p.get('state'), p.get('enqueuedAt') or p.get('createdAt') or p.get('ts'), 'council:', {k: c.get(k) for k in ['verdict','veto','delta'] if isinstance(c, dict)}, 'keys:', list(p.keys())[:15])
    for tr in st.get('trades', [])[:10]:
        print(' trade:', {k: tr.get(k) for k in ['time','date','ts','side','action','name','code','shares','price','reason','pnl','amount'] if k in tr})
