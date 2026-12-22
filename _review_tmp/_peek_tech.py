# -*- coding: utf-8 -*-
import json, sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _intraday as I
for c in ['usCSCO', 'usIBM', 'usPLTR', 'usT', 'usTXN', 'usTMO']:
    t = I._tech(c)
    if t:
        print(c, {k: (round(v, 2) if isinstance(v, float) else v) for k, v in t.items() if k in ('ret20', 'pct', 'volRatio', 'bull', 'newHigh20', 'volUp', 'yangBreak', 'rsStrong', 'comps', 'dd20', 'last', 'date', 'stale')})
    else:
        print(c, None)
