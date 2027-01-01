import json

want = {
    'cn_conservative': [('华翔股份', 25.13, '2026-12-25 10:36:47'), ('峨眉山Ａ', 20.31, '2026-12-25 09:57:22'), ('东信和平', 20.00, '2026-12-29 09:47:48'), ('爱柯迪', 17.86, '2026-12-25 15:11:17')],
    'cn_aggressive': [('华翔股份', 25.12, '2026-12-25 13:52:23'), ('峨眉山Ａ', 20.31, '2026-12-25 09:58:22'), ('爱柯迪', 17.60, '2026-12-28 10:31:42'), ('东信和平', 20.51, '2026-12-28 11:23:06'), ('宇信科技', 22.57, '2026-12-25 14:42:53')],
}
cur_prices = {}
for acc, items in want.items():
    d = json.load(open(f'snap/2027-01-01/raw_{acc}.json', encoding='utf-8'))
    st = d['state']
    rl = st['reviewLog']
    print(f'=== {acc} ===')
    seen_codes = set()
    for name, par, ts in items:
        r = [x for x in rl if x['reviewedAt'] == ts and abs((x.get('priceAtReview') or 0) - par) < 0.01][0]
        code = r['code']
        # find current quote
        q = None
        pq = st.get('poolQuote') or {}
        if isinstance(pq, dict):
            q = pq.get(code) or pq.get(code.lower())
        print(f"\n{ts} {name}({code}) PAR={par} verdict={r['verdict']}")
        print('note:', r['note'])
        if code not in seen_codes:
            seen_codes.add(code)
            rs = [x for x in rl if x['code'] == code and x['reviewedAt'] >= '2026-12-25']
            rs.sort(key=lambda x: x['reviewedAt'])
            print('last review:', rs[-1]['reviewedAt'], 'PAR', rs[-1].get('priceAtReview'))
            print('quote obj:', json.dumps(q, ensure_ascii=False) if not isinstance(q, (int, float)) else q)
            # holdings or other price source
            for k in st.keys():
                if 'quote' in k.lower() or 'price' in k.lower():
                    pass
            # search any dict in st with code key having price
            found = []
            for k, v in st.items():
                if isinstance(v, list):
                    for it in v:
                        if isinstance(it, dict) and str(it.get('code', '')).lower() == code.lower() and ('price' in it or 'close' in it):
                            found.append((k, {kk: it[kk] for kk in it if kk in ('price','preClose','pct','close','changePct')}))
            print('price found in lists:', found[:5])
