import json, collections
cands = {
  'us': ['Shopify'],
  'cn_conservative': ['峨眉山Ａ', '东信和平', '铁流股份', '双环传动', '华翔股份', '宇信科技'],
  'cn_aggressive': ['峨眉山Ａ', '东信和平', '铁流股份', '双环传动', '宇信科技']
}
for acc in ['us', 'cn_conservative', 'cn_aggressive']:
    raw = json.load(open(f'snap/2026-12-28/raw_{acc}.json', encoding='utf-8'))
    st = raw['state']
    f = raw['facts']
    rl = st.get('reviewLog', [])
    today = [r for r in rl if str(r.get('reviewedAt', '')).startswith('2026-12-28')]
    print('===', acc)
    print('today records:', len(today), 'unique codes:', len(set(r['code'] for r in today)), 'verdicts:', collections.Counter(r.get('verdict') for r in today), 'outcomes:', collections.Counter(r.get('outcome') for r in today))
    print('today rules top:', collections.Counter(rule for r in today for rule in r.get('rules', [])).most_common(12))
    print('reviewedToday len:', len(f.get('reviewedToday', [])), 'facts.reviewLog len:', len(f.get('reviewLog', [])))
    for r in today:
        if r.get('verdict') != 'HOLD' or '13:5' in r.get('reviewedAt', ''):
            print('REC:', r['reviewedAt'], r['name'], r['verdict'], r.get('priceAtReview'), r.get('fillPrice'), r['note'][:300])
    names = cands[acc]
    cr = [r for r in rl if r.get('name') in names and str(r.get('reviewedAt', '')) >= '2026-12-21']
    print('candidate records count:', len(cr))
    seen = set()
    for r in cr:
        m = r.get('metrics') or {}
        key = (r['code'], round(r.get('priceAtReview') or 0, 2))
        print(f"  {r['reviewedAt']} {r['name']}({r['code']}) {r['verdict']} P={r.get('priceAtReview')} d={m.get('delta')} r1={m.get('r1Count')} ret20={m.get('ret20')} pct={m.get('pct')} vr={m.get('volRatio')} out={r.get('outcome')} rules={r.get('rules')}")
        if key not in seen:
            print('     note:', r['note'][:350])
            seen.add(key)
    for code in set(r['code'] for r in cr):
        h = [x for x in st.get('holdings', []) if x.get('code') == code]
        p = [x for x in st.get('pool', []) if isinstance(x, dict) and x.get('code') == code]
        print('  PRICE_SRC', code, 'holding:', [(x.get('price'), x.get('pct')) for x in h], 'pool:', [(x.get('price'), x.get('pct')) for x in p][:1])
