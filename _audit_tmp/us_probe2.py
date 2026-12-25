import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _intraday as I
st, s = I.call('/api/state?account=us')
pool = s.get('pool') or {}
items = pool.get('items') if isinstance(pool, dict) else pool
if isinstance(items, dict):
    items = list(items.values())
pmap = {}
for it in (items or []):
    pmap[it.get('code')] = it
hold = [h for h in s.get('holdings', []) if (h.get('shares') or 0) > 0]
for h in hold:
    it = pmap.get(h.get('code')) or {}
    print('HOLD', h.get('code'), 'tags=', it.get('tags'))
for code in ('usGE', 'usRTX', 'usUPS', 'usMETA', 'usNET', 'usHON'):
    it = pmap.get(code) or {}
    print('CAND', code, 'tags=', it.get('tags'))
rl = s.get('reviewLog') or []
print('reviewLog n=', len(rl))
seen = {}
for r in rl:
    code = r.get('code')
    if code in ('usGE', 'usRTX', 'usUPS', 'usMETA', 'usNET', 'usHON'):
        seen.setdefault(code, []).append(r)
for code, rs in seen.items():
    print('===', code, 'records', len(rs))
    for r in rs[-3:]:
        print('  ', r.get('time'), r.get('verdict'), r.get('confidence'), (r.get('note') or '')[:260])
