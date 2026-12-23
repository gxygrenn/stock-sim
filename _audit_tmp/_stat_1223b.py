# -*- coding: utf-8 -*-
import json, re

pats = {
    'R45拦': r'R45高波动禁买|⛔R45|R45 高波动|触R45',
    'R24/R41拦': r'R24触发|R24涨幅透支触发|R41触发|⛔R41|R41双豁免失效|R41\(.*失效|豁免失效|R41令',
    'R19拦': r'R19门槛上抬|R19缩量|R19触发|⛔R19|触R19|R19不豁免|R19跌停',
    'R35拦': r'R35浮亏|R35不触发|R35',
    'R39拦': r'R39熔断|R39强制|熔断COOLDOWN|COOLDOWN熔断',
    'R1未达': r'R1未达',
    'R38': r'R38',
    'R37': r'R37',
    '限买已用': r'限买|已买2/1|当日已买',
    'R15名额': r'R15',
}
for a in ['us', 'cn_conservative', 'cn_aggressive']:
    d = json.load(open(f'snap/2026-12-23/raw_{a}.json', encoding='utf-8'))
    rl = [r for r in (d['facts'].get('reviewLog') or []) if str(r.get('reviewedAt', '')).startswith('2026-12-23')]
    c = {k: 0 for k in pats}
    for r in rl:
        n = r.get('note') or ''
        for k, p in pats.items():
            if re.search(p, n):
                c[k] += 1
    print(a, len(rl), c)
