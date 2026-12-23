# -*- coding: utf-8 -*-
import json

targets = {
    'us': ['usNVDA', 'usMETA', 'usCSCO', 'usGOOGL'],
    'cn_conservative': ['sh603080', 'sz002017', 'sh603809', 'sz002724', 'sz002472', 'sz000888', 'sh603926'],
    'cn_aggressive': ['sh603080', 'sz002017', 'sh603307', 'sh603926', 'sh603809', 'sz000888', 'sz002472'],
}
for a, codes in targets.items():
    d = json.load(open(f'snap/2026-12-23/raw_{a}.json', encoding='utf-8'))
    f = d['facts']
    rl = f.get('reviewLog') or []
    print('=' * 15, a)
    for c in codes:
        rows = [r for r in rl if r.get('code') == c and r.get('verdict') in ('HOLD', 'SELL', 'WAIT') or (r.get('code') == c)]
        if not rows:
            print(c, 'NOT IN reviewLog(tailed 600?)')
            continue
        r = rows[-1]
        print('##', c, r.get('name'), r.get('reviewedAt'), r.get('verdict'), 'priceAtReview', r.get('priceAtReview'), 'px', r.get('price'))
        print('   note:', (r.get('note') or '').replace('\n', ' '))
