# -*- coding: utf-8 -*-
import json, sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _intraday as I
st, s = I.call('/api/state?account=us')
rl = s.get('reviewLog') or []
print('status', st, 'reviewLog len', len(rl))
for r in rl[-6:]:
    print({k: r.get(k) for k in ('time', 'code', 'verdict', 'action', 'outcome', 'confidence', 'ruleSet')})
print('approved pending:', [p.get('code') for p in (s.get('pendingReview') or []) if p.get('state') == 'approved'])
print('waiting now:', [(p.get('code'), p.get('state')) for p in (s.get('pendingReview') or [])])
