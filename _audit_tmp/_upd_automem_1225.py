# -*- coding: utf-8 -*-
p = r"C:\Users\49928\WorkBuddy\automation-2026-12-06-09-20-00\.workbuddy\memory\automations\542678ed-5003-44d4-b654-d39824b69531\memory.md"
s = open(p, encoding="utf-8").read()
lines = s.split("\n")
new_last = "- 2026-12-25 周五：三账户写入成功（us 0 / cnc +2 / cna +1），自查 FAIL=0、WARN=0（一轮过）。us 日间未开盘当日约 0（86,064.49 与 12-24 行逐分相等），上一场 00:23 买 IBM 15@284.94（−0.14%）、亚马逊 12@274.07（+0.05%），6 只持仓 5 涨 1 跌全浮盈、现金 16.7%、74 条/22 只（72 HOLD 2 BUY）、waiting 6（2.8h 剩 21.2h）。cnc 约 +708.64（服务端 todayPnl 与复算一致），11:06 买山西汾酒 45@150.92（+1.30%，系 12-16 清仓 147.69 后第 7 个交易日回补，溢价 +2.19%），现金 31.8%、48 条/27 只（47 HOLD 1 BUY）。cna 约 +417.45（一致），11:07 买泸州老窖 186@91.97（+1.28%，权重 19.8%），现金 36.6%、36 条/16 只（35 HOLD 1 BUY）。误杀候选 25 条（A1/E22/F2，均既有闸门），不落新 R、prompt 未改（R1~R43），参数未调。明细见 `logs/2026-12-25-复盘审计日志.md`、`deliverables/auto-trade/rejection-attribution-2026-12-25.md`。"
cnt = 0
for i, l in enumerate(lines):
    if l.startswith("- 2026-12-23 周三："):
        lines[i] = new_last
        cnt += 1
if cnt != 1:
    raise SystemExit("replace target count=%d" % cnt)
out = "\n".join(lines)
open(p, "w", encoding="utf-8").write(out)
print("replaced last-exec line; lines=%d" % len(lines))
