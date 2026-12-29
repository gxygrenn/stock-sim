import json, re
from datetime import date

day = date(2026, 12, 29)
for acc in ['us', 'cn_conservative', 'cn_aggressive']:
    s = json.load(open(f'snap/2026-12-29/raw_{acc}.json', encoding='utf-8'))['state']
    pq = s.get('poolQuote') or {}
    picked = {}
    for r in s.get('reviewLog') or []:
        if r.get('verdict') != 'HOLD':
            continue
        ts = str(r.get('reviewedAt') or '')
        if len(ts) < 10:
            continue
        try:
            d0 = date.fromisoformat(ts[:10])
        except Exception:
            continue
        td = sum(1 for i in range(1, (day - d0).days + 1) if date.fromordinal(d0.toordinal() + i).weekday() < 5)
        if td < 0 or td > 5:
            continue
        code = r.get('code')
        p0 = r.get('priceAtReview')
        cur = (pq.get(code) or {}).get('price')
        if not p0 or not cur or (cur - p0) / p0 * 100 < 8:
            continue
        if code not in picked or ts < str(picked[code].get('reviewedAt')):
            picked[code] = r
    for c, r in sorted(picked.items(), key=lambda kv: -((pq[kv[0]]['price'] / kv[1]['priceAtReview']) - 1)):
        note = r.get('note') or ''
        m = re.search(r'当日\s*([+-]?[0-9.]+)%', note)
        pre_imp = None
        if m:
            pre_imp = round(r['priceAtReview'] / (1 + float(m.group(1)) / 100), 2)
        cur = pq[c]['price']
        pct_now = pq[c]['pct']
        pre_today = round(cur / (1 + pct_now / 100), 2) if pct_now is not None else None
        print(f"{acc} | {r['name']} | {r['reviewedAt']} | PAR={r['priceAtReview']} | cur={cur} | chg={(cur/r['priceAtReview']-1)*100:.2f}% | pctNow={pct_now} | preToday={pre_today} | notePct={m.group(1) if m else '-'} | impPre={pre_imp}")
