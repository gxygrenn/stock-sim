# -*- coding: utf-8 -*-
# 被否候选的被否后表现：priceAtReview -> 12-21 14:38 快照价（仅保守版）
import json, statistics
from collections import defaultdict

raw = json.load(open('snap/2026-12-21/raw_cn_conservative.json', encoding='utf-8'))
st = raw['state']
pq = st.get('poolQuote') or {}
pq_px = {k: v.get('price') for k, v in pq.items() if isinstance(v, dict)}
rl = st['reviewLog']

# 每 (day, code) 取最后一次评审记录
last = {}
for r in rl:
    day = str(r.get('reviewedAt', ''))[:10]
    if day < '2026-12-15':
        continue
    last[(day, r['code'])] = r

rows = []
for (day, code), r in last.items():
    px0 = r.get('priceAtReview')
    px1 = pq_px.get(code)
    m = r.get('metrics') or {}
    ret20 = m.get('ret20')
    if not px0 or not px1:
        continue
    ret = (px1 / px0 - 1) * 100
    rules = r.get('rules') or []
    if ret20 is not None and ret20 > 25:
        cat = 'ret20>25 (R41)'
    elif 'R24涨幅透支' in rules:
        cat = 'R24 16~25%'
    elif 'R1未达' in rules:
        cat = 'R1未达'
    else:
        cat = '其他:' + ','.join(rules)
    rows.append(dict(day=day, code=code, name=r.get('name'), ret=ret, cat=cat, ret20=ret20, px0=px0, px1=px1))

print('样本(去重日×票):', len(rows))
by = defaultdict(list)
for x in rows:
    by[x['cat']].append(x['ret'])
for k, v in sorted(by.items(), key=lambda kv: -len(kv[1])):
    print(f'{k}: n={len(v)} 均值={statistics.mean(v):+.2f}% 中位={statistics.median(v):+.2f}% 涨占比={sum(1 for x in v if x>0)/len(v):.0%} 最大={max(v):+.1f}% 最小={min(v):+.1f}%')

print('\n明细（12-15~12-18 被否，至今 >+8% 的）:')
for x in sorted(rows, key=lambda x: -x['ret']):
    if x['day'] < '2026-12-21':
        print(f"  {x['day']} {x['name']:6s} 评后至今 {x['ret']:+6.1f}%  20日涨幅 {x['ret20']}%  {x['cat']}  ({x['px0']}->{x['px1']})")
