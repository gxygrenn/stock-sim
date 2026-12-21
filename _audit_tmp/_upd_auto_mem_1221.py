# -*- coding: utf-8 -*-
p = r'C:\Users\49928\WorkBuddy\automation-2026-12-06-09-20-00\.workbuddy\memory\automations\542678ed-5003-44d4-b654-d39824b69531\memory.md'
lines = open(p, encoding='utf-8').read().split('\n')
new = "- 2026-12-21 周一：三账户写入成功（us 0 / cnc +1 / cna +1），自查 FAIL=0、WARN=3（C13 未结算）。us 本场未开盘当日 0（复算，84,908.68 与 12-18 行逐分相等），2 只持仓、现金 67.0%，周末 6 条 waiting 今晨 TTL 作废、4 条午间重入队；cnc 约 +573.65（复算，恒生电子 +5.27% 贡献 +739 元，6 只中 2 涨 4 跌），0 成交，评审 18 条/12 只全 HOLD（R24/R41 17 条）；cna 约 +179.84（复算），09:59 移动止盈卖核电 50@9.46（−3.24 元，卖后 −0.32%），9 只中 5 涨 4 跌，评审 13 条/8 只全 HOLD。误杀 0（三户候选均空），不落新 R（R1~R41 未改），参数未调（12-17 新参未满 3 日）。明细见 `logs/2026-12-21-复盘审计日志.md`、`deliverables/auto-trade/rejection-attribution-2026-12-21.md`。"
idx = [i for i, l in enumerate(lines) if l.startswith('- 2026-12-19 周六：')]
assert len(idx) == 1, idx
lines[idx[0]] = new
open(p, 'w', encoding='utf-8').write('\n'.join(lines))
print('updated line', idx[0] + 1)
