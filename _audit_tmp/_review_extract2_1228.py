import json, collections
cands = {
  'us': ['Shopify'],
  'cn_conservative': ['峨眉山Ａ', '东信和平', '铁流股份', '双环传动', '华翔股份', '宇信科技'],
  'cn_aggressive': ['峨眉山Ａ', '东信和平', '铁流股份', '双环传动', '宇信科技']
}
out = []
for acc in ['us', 'cn_conservative', 'cn_aggressive']:
    raw = json.load(open(f'snap/2026-12-28/raw_{acc}.json', encoding='utf-8'))
    st = raw['state']
    f = raw['facts']
    rl = st.get('reviewLog', [])
    today = [r for r in rl if str(r.get('reviewedAt', '')).startswith('2026-12-28')]
    out.append(f"=== {acc} ===")
    out.append(f"today records={len(today)} unique_codes={len(set(r['code'] for r in today))} verdicts={dict(collections.Counter(r.get('verdict') for r in today))} outcomes={dict(collections.Counter(r.get('outcome') for r in today))} reviewedToday={len(f.get('reviewedToday', []))}")
    out.append(f"today rules top: {collections.Counter(rule for r in today for rule in r.get('rules', [])).most_common(15)}")
    for r in today:
        if r.get('verdict') != 'HOLD' or '13:5' in r.get('reviewedAt', '') or '000568' == r.get('code', '')[-6:]:
            out.append(f"TODAY NONHOLD/BUY/CNA-LZ: {r['reviewedAt']} {r['name']} {r['verdict']} P={r.get('priceAtReview')} fill={r.get('fillPrice')} note={r['note'][:260]}")
    names = cands[acc]
    cr = [r for r in rl if r.get('name') in names and str(r.get('reviewedAt', '')) >= '2026-12-21']
    out.append(f"candidate records count: {len(cr)}")
    # group by code, show earliest record matching candidate time, plus 1-2 distinct rule sets
    bycode = collections.defaultdict(list)
    for r in cr:
        bycode[r['code']].append(r)
    for code, rs in bycode.items():
        rs.sort(key=lambda x: x['reviewedAt'])
        out.append(f"-- {code} {rs[0]['name']} total_recs={len(rs)} window=[{rs[0]['reviewedAt']} .. {rs[-1]['reviewedAt']}] minP={min(x.get('priceAtReview') or 0 for x in rs)} maxP={max(x.get('priceAtReview') or 0 for x in rs)}")
        # pick earliest and latest and any unique rule combos
        shown = []
        for r in rs[:1] + rs[-1:] + [x for x in rs if len(x.get('rules', [])) > 2][:2]:
            m = r.get('metrics') or {}
            out.append(f"   {r['reviewedAt']} {r['verdict']} P={r.get('priceAtReview')} d={m.get('delta')} r1={m.get('r1Count')} ret20={m.get('ret20')} pct={m.get('pct')} vr={m.get('volRatio')} rules={r.get('rules')}")
            out.append(f"      note: {r['note'][:320]}")
    # also check expired / vetoed / initial checks for these codes in facts or state log
open('_audit_tmp/_review_summary_1228.txt', 'w', encoding='utf-8').write('\n'.join(out))
print('wrote', len(out), 'lines')
