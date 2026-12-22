import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _intraday as I
st, s = I.call('/api/state?account=us')
print('status', st)
codes = ['usTME','usVZ','usAVGO','usSHOP','usNET','usCMCSA','usTMO']
pool = s.get('pool') or []
print('--- pool entries')
for e in pool:
    if isinstance(e, dict) and e.get('code') in codes:
        print(json.dumps({k: e.get(k) for k in ['code','name','tags','sector','industry','price','pct','delta','ret20','volRatio','score']}, ensure_ascii=False))
print('--- quotes / signals')
print('quote', json.dumps({k:s.get('quote',{}).get(k) for k in codes if k in (s.get('quote') or {})}, ensure_ascii=False)[:800])
sig = s.get('signals') or {}
print('signals type', type(sig))
if isinstance(sig, dict):
    for c in codes:
        v = sig.get(c)
        if v is not None:
            print(c, json.dumps(v, ensure_ascii=False)[:600])
print('--- trades since 2026-12-01 for codes')
for t in s.get('trades', []):
    if t.get('time','') >= '2026-12-01' and t.get('code') in codes:
        print(json.dumps(t, ensure_ascii=False)[:350])
print('--- all trades since 2026-12-10 (any code)')
for t in s.get('trades', []):
    if t.get('time','') >= '2026-12-10':
        print(t.get('time'), t.get('side'), t.get('code'), t.get('name'), t.get('price'), t.get('qty'), t.get('amount'), str(t.get('reason'))[:60])
print('--- reviewLog today-ish for codes')
for r in s.get('reviewLog', []):
    if r.get('code') in codes and r.get('reviewedAt','') >= '2026-12-21 00:00':
        print(r.get('reviewedAt'), r.get('code'), r.get('verdict'), r.get('priceAtReview'), 'fill=', r.get('fillPrice'), r.get('fillTime'), '|', str(r.get('note'))[:90])
print('--- roundTrades/history recent')
print('roundTrades', json.dumps(s.get('roundTrades'), ensure_ascii=False)[:800])
print('idx', s.get('idx'), 'nextDate', s.get('nextDate'))
