import json
import _intraday as I

for acct in ['cn_conservative', 'cn_aggressive']:
    st, s = I.call('/api/state?account=' + acct)
    print('=====', acct)
    log = s.get('reviewLog') or []
    for r in log[-80:]:
        if str(r.get('reviewedAt') or r.get('time') or '').startswith('2026-12-15'):
            print(json.dumps(r, ensure_ascii=False)[:420])
    print('--- trades today')
    for t in (s.get('trades') or []):
        if str(t.get('time', '')).startswith('2026-12-15'):
            print(json.dumps(t, ensure_ascii=False))
    print('--- pool tags for candidates')
    pool = s.get('pool') or []
    want = {'sh600933', 'sz002017', 'sh603112', 'sh603027', 'sz002415', 'sz002236', 'sz000888', 'sh603370', 'sz002226'}
    for p in pool:
        if isinstance(p, dict) and p.get('code') in want:
            print(' ', p.get('code'), p.get('name'), p.get('tags'), list(p.keys()))
    print('--- marketContext')
    print(json.dumps(s.get('marketContext'), ensure_ascii=False)[:600])
