# -*- coding: utf-8 -*-
# 全量：12-15~12-18 被否候选 -> 12-21 14:38，ret20 从 metrics 或 note 解析
import json, re, statistics

def get_ret20(r):
    m = r.get('metrics') or {}
    if m.get('ret20') is not None:
        return float(m['ret20'])
    n = r.get('note') or ''
    for pat in [r'20日\+([\d.]+)%', r'近20日已涨([\d.]+)%', r'20日已涨([\d.]+)%', r'近20日\+([\d.]+)%', r'20日涨幅([\d.]+)%', r'近20日已涨([\d.]+)%']:
        mm = re.search(pat, n)
        if mm:
            return float(mm.group(1))
    return None

def analyze(acct, show=False):
    raw = json.load(open(f'snap/2026-12-21/raw_{acct}.json', encoding='utf-8'))
    st = raw['state']
    pq = {k: v.get('price') for k, v in (st.get('poolQuote') or {}).items() if isinstance(v, dict) and v.get('price')}
    last = {}
    for r in st['reviewLog']:
        day = str(r.get('reviewedAt', ''))[:10]
        if '2026-12-15' <= day <= '2026-12-18':
            last[(day, r['code'])] = r
    rows = []
    for (day, code), r in last.items():
        px0, px1 = r.get('priceAtReview'), pq.get(code)
        if not px0 or not px1:
            continue
        ret20 = get_ret20(r)
        rows.append(dict(day=day, name=r.get('name'), ret=(px1/px0-1)*100, ret20=ret20, rules=r.get('rules')))
    print('=====', acct, 'n=', len(rows), 'ret20 missing', sum(1 for x in rows if x['ret20'] is None))
    bins = [(0, 12), (12, 16), (16, 20), (20, 25), (25, 30), (30, 40), (40, 200)]
    for lo, hi in bins:
        v = [x['ret'] for x in rows if x['ret20'] is not None and lo < x['ret20'] <= hi]
        if v:
            print(f'  ret20 ({lo},{hi}]: n={len(v)} 均值={statistics.mean(v):+.2f}% 中位={statistics.median(v):+.2f}% 涨占比={sum(1 for x in v if x>0)/len(v):.0%}')
    if show:
        for x in sorted([x for x in rows if x['ret20'] is not None and x['ret20'] > 16], key=lambda x: x['ret20']):
            print(f"   {x['day']} {x['name']:5s} ret20={x['ret20']:.0f}% ret={x['ret']:+.1f}% rules={x['rules']}")

for a in ['cn_conservative', 'cn_aggressive']:
    analyze(a, show=(a == 'cn_conservative'))
