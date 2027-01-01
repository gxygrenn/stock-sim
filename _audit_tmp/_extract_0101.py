# -*- coding: utf-8 -*-
import json

cands = {
    'cn_conservative': ['sh603112', 'sz000888', 'sz002017', 'sh600933'],
    'cn_aggressive': ['sh603112', 'sz000888', 'sh600933', 'sz002017', 'sz300674'],
}
# resolve codes by name first
for acc in ['cn_conservative', 'cn_aggressive']:
    d = json.load(open(f'snap/2027-01-01/raw_{acc}.json', encoding='utf-8'))
    st = d['state']
    rl = st['reviewLog']
    names = {'华翔股份','峨眉山Ａ','东信和平','爱柯迪','宇信科技'}
    targets = {}
    for r in rl:
        if r.get('name') in names:
            targets.setdefault(r['code'], []).append(r)
    print(f'\n================ {acc} ================')
    for code, rs in targets.items():
        rs.sort(key=lambda r: r['reviewedAt'])
        # last 5 trading days filter (reviewedAt >= 2026-12-25)
        rs5 = [r for r in rs if r['reviewedAt'] >= '2026-12-25']
        last_r = rs5[-1]
        print(f"\n--- {last_r['name']} {code} 共{len(rs5)}条(12-25起)，首评 {rs5[0]['reviewedAt']} PAR {rs5[0].get('priceAtReview') or rs5[0].get('par')}，末评 {last_r['reviewedAt']} PAR {last_r.get('priceAtReview') or last_r.get('par')} ---")
        # print first review full note and last review note
        for r in [rs5[0], last_r]:
            par = r.get('priceAtReview') or r.get('par')
            cur = None
            # find quote price from poolQuote or holdings
            print(f"  [{r['reviewedAt']}] {r.get('verdict')} PAR={par} keys={list(r.keys())}")
            print('   note:', r.get('note') or r.get('reason'))
    # pool quotes for candidates
    pq = st.get('poolQuote') or {}
    print('poolQuote type:', type(pq).__name__)

# us details
d = json.load(open('snap/2027-01-01/raw_us.json', encoding='utf-8'))
st = d['state']
print('\n================ US ================')
for tr in st['trades'][:6]:
    print(json.dumps(tr, ensure_ascii=False))
# dec 31 reviewLog BUY or notable
rl31 = [r for r in st['reviewLog'] if str(r.get('reviewedAt','')).startswith('2026-12-31')]
for r in rl31:
    if r.get('verdict') != 'HOLD':
        print('12-31 non-HOLD:', r['reviewedAt'], r['name'], r['verdict'], r.get('note'))
print('us 12-31~01-01 review note samples:')
for r in st['reviewLog'][:5]:
    print(r['reviewedAt'], r['name'], r['verdict'], r.get('delta'), (r.get('note') or '')[:200])
# check state.log recent for settlement/expire/rejected
for line in (st.get('log') or [])[:40]:
    print('LOG:', line if isinstance(line, str) else json.dumps(line, ensure_ascii=False))
