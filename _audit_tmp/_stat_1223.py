# -*- coding: utf-8 -*-
import json, re
from collections import Counter, defaultdict

cats = {
    'R45高波动': 'R45',
    'R41/R24涨幅': 'R41|R24|涨幅透支',
    'R19回踩/跌停': 'R19',
    'R35浮亏加仓': 'R35',
    'R39熔断': 'R39|熔断',
    'R15名额': 'R15|名额',
    'R38快讯': 'R38',
    'R37快讯卖': 'R37|快讯卖',
}
for a in ['us', 'cn_conservative', 'cn_aggressive']:
    d = json.load(open(f'snap/2026-12-23/raw_{a}.json', encoding='utf-8'))
    rl = [r for r in (d['facts'].get('reviewLog') or []) if str(r.get('reviewedAt', '')).startswith('2026-12-23')]
    print('=' * 12, a, 'recs', len(rl), 'uniq', len({r['code'] for r in rl}))
    by = defaultdict(Counter)
    for r in rl:
        n = r.get('note') or ''
        for k, p in cats.items():
            if re.search(p, n):
                by[r['code']][k] += 1
    uv = {}
    for r in rl:
        uv.setdefault(r['code'], Counter())[r['verdict']] += 1
    for c, v in uv.items():
        print(' ', c, dict(v), dict(by[c]))
    rc = Counter()
    for r in rl:
        n = r.get('note') or ''
        for k, p in cats.items():
            if re.search(p, n):
                rc[k] += 1
    print(' rec-level cats:', dict(rc))
    w = d['facts'].get('pendingReview') or []
    for x in w:
        print('   W', {k: x.get(k) for k in ['name', 'code', 'direction', 'waitH', 'initialVerdict', 'delta', 'waitedH', 'reviewedAt'] if k in x})
    print(' pending keys sample:', list(w[0].keys()) if w else None)
