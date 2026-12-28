import json
for acc in ['us', 'cn_conservative', 'cn_aggressive']:
    raw = json.load(open(f'snap/2026-12-28/raw_{acc}.json', encoding='utf-8'))
    st = raw['state']
    f = raw['facts']
    print('===', acc, 'priceMode=', f.get('priceMode'), 'todayPnl=', st.get('todayPnl'), f.get('todayPnl'))
    print('top-level state keys with order/queue/approved:', [k for k in st.keys() if any(w in k.lower() for w in ['order', 'queue', 'appr', 'pend', 'pos'])])
    for k in st.keys():
        if any(w in k.lower() for w in ['order', 'queue', 'appr', 'pend']) and isinstance(st[k], list) and st[k]:
            print(' ', k, len(st[k]), json.dumps(st[k][:3], ensure_ascii=False)[:800])
    if acc == 'us':
        s = 0
        for h in st['holdings']:
            if h.get('shares', 0) > 0:
                pc = h.get('preClose')
                p = h.get('price')
                diff = h['shares'] * (p - pc) if pc else 0
                s += diff
                print('  us hold:', h.get('name'), 'sh', h['shares'], 'price', p, 'preClose', pc, 'pct', h.get('pct'), 'pnl', h.get('pnl'), diff)
        print('  sum diff vs preClose:', round(s, 2))
        print('  us last 5 logs:', st.get('log', [])[-5:])
    if acc == 'cn_conservative':
        for r in st['reviewLog']:
            if r['code'] == 'sh600809' and r['reviewedAt'].startswith('2026-12-28'):
                print('  cnc LZJ review:', json.dumps({k: r.get(k) for k in ['reviewedAt', 'verdict', 'priceAtReview', 'fillPrice', 'outcome']}, ensure_ascii=False))
