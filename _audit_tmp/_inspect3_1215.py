import json
import _intraday as I

for acct in ['cn_aggressive', 'cn_conservative']:
    st, s = I.call('/api/state?account=' + acct)
    cash = s.get('cash')
    hols = [p for p in s.get('holdings', []) if p.get('shares', 0) > 0]
    tot = cash + sum(p['shares'] * p['price'] for p in hols)
    pool = {p['code']: p for p in (s.get('pool') or []) if isinstance(p, dict)}
    print('=====', acct, 'tot', round(tot, 2), 'cash', round(cash, 2))
    ind = {}
    for p in hols:
        tags = (pool.get(p['code']) or {}).get('tags')
        mv = p['shares'] * p['price']
        first = tags[0] if tags else None
        print('  ', p['code'], p['name'], 'mv', round(mv), 'w%', round(mv / tot * 100, 1), 'tags', tags)
        ind[first] = ind.get(first, 0) + mv
    print('  industry mv:', {k: (round(v), round(v / tot * 100, 1)) for k, v in ind.items()})
    for c in ['sh603370', 'sz000888', 'sh600933', 'sz002226']:
        print('  cand', c, (pool.get(c) or {}).get('tags'), (pool.get(c) or {}).get('name'))
