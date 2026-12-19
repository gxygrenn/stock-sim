# -*- coding: utf-8 -*-
p = r"C:\Users\49928\WorkBuddy\automation-2026-12-06-09-20-00\.workbuddy\memory\automations\542678ed-5003-44d4-b654-d39824b69531\memory.md"
s = open(p, encoding="utf-8").read()
head = "## 最近一次执行（只留一行状态）\n"
i = s.index(head) + len(head)
j = s.find("\n\n## ", i)
new = ("- 2026-12-19 周六：三账户写入成功（us 0 / cnc -1 / cna -1），自查 FAIL=0、WARN=3（C13 未结算）。"
       "us 覆盖美东 12-18 场约 +210.76（复算 84,908.68−84,697.92；22:37 思科 100@128.12 目标止盈 +1,053.71，00:39 赛默飞 BUY 19@720.44 收盘 −1.12% 追高；持 2 只，现金 67.0%；评审 39 条/去重 15 只：38 HOLD+1 BUY）；"
       "cnc/cna 周六休市当日 0（复算，净值 91,158.91 / 87,278.96 与 12-18 行相同），0 成交 0 评审，各 6 条 waiting 12-18 19:37 入队将于 19:37 撞 24h TTL。"
       "误杀 3 条 / 1 标的（us 思科 12-17 三轮 @120.15→130.97 +9.0%）归 F 熔断＋并行 R24/R1，不落新 R（维持 R1~R41），prompt 未改。"
       "参数未调（us 退出参数 1440 组网格回测判过拟合；A 股 12-17 新参未满 3 日）。"
       "周六周度对账：买入 2/4=50.0%、专家团 SELL 6/9=66.7%、机制卖出 1/7、realized −1,644.60、净值 us −0.82%/cnc −1.59%/cna −1.35%，仍不可靠。"
       "明细见 `logs/2026-12-19-复盘审计日志.md`、`deliverables/auto-trade/rejection-attribution-2026-12-19.md`、`review-audit-2026-12-19.md`。")
out = s[:i] + new + s[j:]
open(p, "w", encoding="utf-8").write(out)
print("ok", len(new))
