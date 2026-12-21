# -*- coding: utf-8 -*-
import json, re, statistics
d = json.load(open('snap/2026-12-21/raw_cn_conservative.json', encoding='utf-8')); st = d['state']
pq = {k: v.get('price') for k, v in (st.get('poolQuote') or {}).items() if isinstance(v, dict)}
last = {}
for r in st['reviewLog']:
    day = str(r.get('reviewedAt', ''))[:10]
    if '2026-12-15' <= day <= '2026-12-18':
        last[(day, r['code'])] = r

def r20(r):
    m = r.get('metrics') or {}
    if m.get('ret20') is not None:
        return float(m['ret20'])
    n = r.get('note') or ''
    mm = re.search(r'20日\+?([\d.]+)%', n) or re.search(r'近20日已涨([\d.]+)%', n)
    return float(mm.group(1)) if mm else None

rows = []
for (day, co), r in last.items():
    if r.get('verdict') != 'HOLD':
        continue
    p0, p1 = r.get('priceAtReview'), pq.get(co)
    if not p0 or not p1:
        continue
    rows.append((r.get('name'), day, r20(r), (p1 / p0 - 1) * 100, tuple(r.get('rules') or [])))

def stat(name, f):
    v = [x[3] for x in rows if f(x)]
    if not v:
        print(name, 'n=0'); return
    print('%s n=%d mean %+.2f%% median %+.2f%% up %.0f%% max %+.1f%%' % (
        name, len(v), statistics.mean(v), statistics.median(v), 100 * sum(1 for a in v if a > 0) / len(v), max(v)))

stat('all HOLD', lambda x: True)
stat('R24 16~25', lambda x: 'R24涨幅透支' in x[4] and x[2] is not None and 16 <= x[2] <= 25)
stat('ret20>25', lambda x: x[2] is not None and x[2] > 25)
stat('ret20 25~35', lambda x: x[2] is not None and 25 < x[2] <= 35)
stat('ret20 >35', lambda x: x[2] is not None and x[2] > 35)
stat('R1未达 nor24', lambda x: 'R1未达' in x[4] and 'R24涨幅透支' not in x[4])
stat('ret20 16~25 any rules', lambda x: x[2] is not None and 16 <= x[2] <= 25)
for x in rows:
    if x[2] is not None and 16 <= x[2] <= 25:
        print('  band', x[0], x[1], x[2], round(x[3], 1), x[4])
