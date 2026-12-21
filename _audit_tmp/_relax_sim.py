# -*- coding: utf-8 -*-
# 反事实：放宽 R24/R41 后，12-15~12-18 被否候选中有几只被「放行」，各自评后涨幅
import json, re, statistics

def get_ret20(r):
    m = r.get('metrics') or {}
    if m.get('ret20') is not None:
        return float(m['ret20'])
    n = r.get('note') or ''
    mm = re.search(r'20日\+?([\d.]+)%', n) or re.search(r'近20日已涨([\d.]+)%', n)
    return float(mm.group(1)) if mm else None

raw = json.load(open('snap/2026-12-21/raw_cn_conservative.json', encoding='utf-8'))
st = raw['state']
pq = {k: v.get('price') for k, v in (st.get('poolQuote') or {}).items() if isinstance(v, dict) and v.get('price')}
last = {}
for r in st['reviewLog']:
    day = str(r.get('reviewedAt', ''))[:10]
    if '2026-12-15' <= day <= '2026-12-18':
        last[(day, r['code'])] = r

rows = []
for (day, code), r in last.items():
    if (r.get('verdict') or '') not in ('HOLD', 'SELL'):
        continue
    px0, px1 = r.get('priceAtReview'), pq.get(code)
    if not px0 or not px1:
        continue
    m = r.get('metrics') or {}
    rules = r.get('rules') or []
    if 'R24涨幅透支' not in rules:
        continue
    rows.append(dict(day=day, name=r.get('name'), ret=(px1/px0-1)*100, ret20=get_ret20(r), pct=m.get('pct'), vr=m.get('volRatio'), rules=rules))

print('R24-blocked samples:', len(rows))
others_block = lambda x: any(k in x['rules'] for k in ['R19跌停不追', 'R19回踩', 'R1未达', 'R39熔断禁买', 'R1达标但服从仓位否决', 'R1达标但服从熔断', 'R22持仓', 'R8处置', 'R23减半'])
for label, thr, cap in [('现状 16/25', 16, 25), ('A 20/30', 20, 30), ('B 25/35', 25, 35), ('C 25/无上限', 25, 999)]:
    freed = []
    for x in rows:
        r20 = x['ret20']
        if r20 is None:
            continue
        if r20 < thr:
            freed.append(x); continue
        if r20 <= cap and x['pct'] is not None and 2 <= x['pct'] < 5 and (x['vr'] or 0) >= 1.2:
            freed.append(x); continue
    buy = [x for x in freed if not others_block(x)]
    def fmt(v):
        return f'n={len(v)} 均值={statistics.mean([x["ret"] for x in v]):+.2f}% 中位={statistics.median([x["ret"] for x in v]):+.2f}%' if v else 'n=0'
    print(f'{label}: 放行 {len(freed)} 只 (全) | {fmt(freed)} | 仅它因不拦 {len(buy)} 只 {fmt(buy)}')
    if label == 'B 25/35':
        print('   放行明细:', ', '.join(f"{x['name']}({x['ret']:+.1f}%,{'其他拦:'+','.join([k for k in x['rules'] if k!='R24涨幅透支']) or '无其他拦'})" for x in freed))
