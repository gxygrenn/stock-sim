# -*- coding: utf-8 -*-
import json, statistics
from collections import defaultdict

raw = json.load(open('snap/2026-12-21/raw_cn_conservative.json', encoding='utf-8'))
st = raw['state']
pq_now = {k: v.get('price') for k, v in (st.get('poolQuote') or {}).items() if isinstance(v, dict)}
rl = st['reviewLog']

last = {}
for r in rl:
    day = str(r.get('reviewedAt', ''))[:10]
    if day >= '2026-12-15':
        last[(day, r['code'])] = r

by = defaultdict(list)
detail = []
for (day, code), r in last.items():
    px0, px1 = r.get('priceAtReview'), pq_now.get(code)
    if not px0 or not px1:
        continue
    ret = (px1 / px0 - 1) * 100
    m = r.get('metrics') or {}
    rules = r.get('rules') or []
    if m.get('ret20') is not None and m['ret20'] > 25:
        cat = 'R41(ret20>25)'
    elif 'R24涨幅透支' in rules:
        cat = 'R24(16~25%)'
    elif 'R1未达' in rules:
        cat = 'R1未达'
    else:
        cat = '其他'
    if day < '2026-12-21':
        by[cat].append(ret)
        detail.append((day, r.get('name'), ret, cat, m.get('ret20')))

print('== 仅 12-15~12-18 被否、至 12-21 14:38（剔除今日 0 变动样本）')
for k, v in sorted(by.items(), key=lambda kv: -len(kv[1])):
    print(f'{k}: n={len(v)} 均值={statistics.mean(v):+.2f}% 中位={statistics.median(v):+.2f}% 涨占比={sum(1 for x in v if x>0)/len(v):.0%} 最大={max(v):+.1f}%')

# 基准：基准指数与池子等权
def snap_day(day):
    d = json.load(open(f'snap/{day}/raw_cn_conservative.json', encoding='utf-8'))
    return d['state']
for d0, d1 in [('2026-12-15', '2026-12-21')]:
    s0, s1 = snap_day(d0), snap_day(d1)
    i0 = (s0.get('quote') or {}).get('price'); i1 = (s1.get('quote') or {}).get('price')
    print(f'上证 {d0} {i0} -> {d1} {i1} = {(i1/i0-1)*100:+.2f}%')
    p0 = {k: v.get('price') for k, v in (s0.get('poolQuote') or {}).items() if isinstance(v, dict) and v.get('price')}
    p1 = {k: v.get('price') for k, v in (s1.get('poolQuote') or {}).items() if isinstance(v, dict) and v.get('price')}
    common = [k for k in p0 if k in p1]
    rets = [(p1[k] / p0[k] - 1) * 100 for k in common]
    print(f'池子等权 {d0}->{d1}: n={len(rets)} 均值={statistics.mean(rets):+.2f}% 中位={statistics.median(rets):+.2f}%')

# 账户净值同期
for day in ['2026-12-15', '2026-12-21']:
    s = snap_day(day)
    print(day, 'total', s.get('total'), 'cash', s.get('cash'))
