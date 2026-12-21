# -*- coding: utf-8 -*-
import json
from collections import Counter
d = json.load(open('snap/2026-12-21/raw_cn_conservative.json', encoding='utf-8'))
st = d['state']; rl = st['reviewLog']

def cat(r):
    n = r.get('note') or ''
    if '熔断' in n or 'R39' in n: return 'R39熔断禁买'
    if 'R41' in n or ('>25%' in n and 'R24' in n): return 'R41/R24>25%'
    if 'R24' in n or '涨幅透支' in n: return 'R24涨幅透支'
    if 'R1未达' in n or 'δ' in n or 'delta' in n: return 'R1未达'
    return '其他'

print('== 12-15..12-21 每日去重标的 & 主拦截')
tot = 0
for day in ['2026-12-15', '2026-12-16', '2026-12-17', '2026-12-18', '2026-12-21']:
    rows = [r for r in rl if str(r.get('reviewedAt', ''))[:10] == day]
    codes = {}
    for r in rows:
        codes.setdefault(r['code'], []).append(r)
    c = Counter()
    for code, rs in codes.items():
        cats = set(cat(r) for r in rs)
        if 'R39熔断禁买' in cats: c['R39熔断'] += 1
        elif 'R41/R24>25%' in cats: c['R41拦截(>25%)'] += 1
        elif 'R24涨幅透支' in cats: c['仅R24'] += 1
        elif 'R1未达' in cats: c['R1未达'] += 1
        else: c['其他'] += 1
    print(day, '条数', len(rows), '去重', len(codes), dict(c))
    tot += len(codes)
print('合计去重(日累计)', tot)

for day in ['2026-12-18', '2026-12-21']:
    rows = [r for r in rl if str(r.get('reviewedAt', ''))[:10] == day]
    r1pass = [r for r in rows if any(k in (r.get('note') or '') for k in ['R1命中', 'R1达标', 'R1 命中', 'R1 达标'])]
    print(day, 'R1已命中/达标但被否:', len(r1pass), '/', len(rows))

for l in st.get('log', []):
    if '熔断' in l.get('msg', ''):
        print('LOG', l.get('time'), l.get('msg')[:130])

# cooldown records
cd = st.get('config', {}).get('cooldownUntil') or st.get('cooldown') or st.get('cooldownUntil')
print('cooldown fields:', {k: st.get(k) for k in st if 'cool' in k.lower() or 'circuit' in k.lower() or 'halt' in k.lower() or 'breaker' in k.lower()})
