# -*- coding: utf-8 -*-
"""发布前备份：拉三账户 state 落 backup/<stamp>/，只读不写服务端。"""
import sys, os, json
sys.path.insert(0, os.getcwd())
import _intraday as I

stamp = sys.argv[1]
out = os.path.join('backup', stamp)
os.makedirs(out, exist_ok=True)
for acc in ('us', 'cn_conservative', 'cn_aggressive'):
    st, s = I.call('/api/state?account=' + acc)
    if not isinstance(s, dict) or 'holdings' not in s:
        print('FAIL %-16s http=%s %s' % (acc, st, str(s)[:120]))
        continue
    with open(os.path.join(out, acc + '.json'), 'w', encoding='utf-8') as f:
        f.write(json.dumps(s, ensure_ascii=False))
    held = [h for h in s['holdings'] if (h.get('shares') or 0) > 0]
    print('%-16s http=%s cash=%10.2f holds=%2d pending=%d'
          % (acc, st, s.get('cash', 0), len(held), len(s.get('pendingReview') or [])))
