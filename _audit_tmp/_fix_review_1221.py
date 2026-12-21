# -*- coding: utf-8 -*-
import json, sys
sys.stdout.reconfigure(encoding='utf-8')
p = '_reviews_daily_1221.json'
d = json.load(open(p, encoding='utf-8'))
by = {a['account']: a for a in d}

us = by['us']
us['bullets'][5] = "被否后涨超 8%（近5交易日）：6 条，甲骨文 +22.2%、英伟达 +18.5%、CrowdStrike +10.3% 等。"

cnc = by['cn_conservative']
cnc['bullets'][5] = "待评审 6 条：爱柯迪/恒生电子 δ3.9、恒丰/诺禾 3.4、石头 3.3，14:38 入队；被否后涨超8%近5日 7 条，新疆火炬 +26.6% 等。"
cnc['lessons'][0] = "R41 落地后首个交易日：12 只去重候选中 10 只被 R41/R24 拦（18 条记录中 17 条含 R24），仅诺禾致源 R1 未达，零放行；误杀窗口改近5交易日后检出 7 条（新疆火炬 +26.6% 等），已落地 R42/R43。"

cna = by['cn_aggressive']
cna['bullets'][5] = "待评审 6 条：豪能 4.9、华翔/雷赛 4.4、恒生/爱柯迪 3.9、石头 3.3，14:05 入队；被否后涨超8%近5日 5 条，新疆火炬+26.7%等。"
cna['lessons'][0] = "核电 50 股 473 元按移动止盈清仓，5.24 元佣金占金额 1.1%，卖后仅跌 0.32%（避损约 1.5 元），净实现 −3.24 元；千元以下碎仓的机制卖出净收益为负，属最小卖出额与佣金白名单外。"

ok = True
for a in d:
    if len(a['summary']) > 300: print('summary too long', a['account'], len(a['summary'])); ok = False
    for i, b in enumerate(a['bullets']):
        print(a['account'], 'b%d' % i, len(b))
        if len(b) > 80: print('  BULLET TOO LONG'); ok = False
    for l in a['lessons']:
        print(a['account'], 'lesson', len(l))
        if len(l) > 120: print('  LESSON TOO LONG'); ok = False
assert ok, 'length check failed'
json.dump(d, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('saved', p)
