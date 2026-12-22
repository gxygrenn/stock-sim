import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _intraday as I
st, s = I.call('/api/state?account=us')
print('holdings:')
for h in s.get('holdings', []):
    if h.get('shares',0)>0:
        print(h.get('code'), h.get('name'), h.get('shares'), 'cost', h.get('cost'), 'price', h.get('price'))
print('cash', s.get('cash'))
print('--- trades since 2026-12-21 23:00')
for t in s.get('trades', []):
    if t.get('time','') >= '2026-12-21 23:00':
        print(t.get('time'), t.get('side'), t.get('code'), t.get('name'), t.get('price'), t.get('qty'), t.get('amount'), str(t.get('reason'))[:80])
print('--- pendingReview states')
for p in s.get('pendingReview') or []:
    print(p.get('code'), p.get('state'), p.get('verdict'), p.get('reviewedAt'), p.get('candidateId'))
print('--- reviewLog for usTME latest')
for r in [x for x in s.get('reviewLog', []) if x.get('code')=='usTME'][-2:]:
    print(r.get('reviewedAt'), r.get('verdict'), r.get('outcome'), r.get('fillPrice'), r.get('fillTime'), r.get('priceAtReview'))
