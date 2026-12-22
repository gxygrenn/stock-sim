import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _intraday as I
st, s = I.call('/api/state?account=us')
codes = ['usTME','usVZ','usAVGO','usSHOP','usNET','usCMCSA','usTMO']
print('--- all trades for codes since 2026-11-01')
for t in s.get('trades', []):
    if t.get('time','') >= '2026-11-01' and t.get('code') in codes:
        print(t.get('time'), t.get('side'), t.get('code'), t.get('price'), t.get('qty'), t.get('pnlPct'), str(t.get('reason'))[:50])
print('--- holdings full')
for h in s.get('holdings', []):
    if h.get('shares',0)>0:
        print(json.dumps(h, ensure_ascii=False))
print('--- poolQuote selected')
pq = s.get('poolQuote') or {}
for c in codes:
    v = pq.get(c)
    if v is not None:
        print(c, json.dumps(v, ensure_ascii=False)[:300])
print('--- marketContext')
mc = s.get('marketContext') or {}
print(json.dumps(mc, ensure_ascii=False)[:1200])
print('--- reviewLog notes containing 跨日/同一美股时段/零点')
for r in s.get('reviewLog', []):
    n = str(r.get('note'))
    if any(w in n for w in ['跨日','同一美股时段','零点','新一天']):
        print(r.get('reviewedAt'), r.get('code'), r.get('verdict'), n[:160])
print('--- last 3 reviewLog verdict usVZ')
for r in [x for x in s.get('reviewLog', []) if x.get('code')=='usVZ'][-4:]:
    print(r.get('reviewedAt'), r.get('verdict'), r.get('note')[:200])
