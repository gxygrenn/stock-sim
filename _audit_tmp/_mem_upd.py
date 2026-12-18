import io, re
p = r"C:\Users\49928\WorkBuddy\automation-2026-12-06-09-20-00\.workbuddy\memory\automations\542678ed-5003-44d4-b654-d39824b69531\memory.md"
t = open(p, encoding="utf-8").read()
new = "- 2026-12-18 周五：三账户写入成功（us +1 / cnc +1 / cna 0），自查 FAIL=0、WARN=3（C13 未结算）。us 日间未开盘当日约 0（12-17 美东场已结算 +726.78，隔夜 01:41 博通 BUY 37@383.11 浮盈 +1.55%）；cnc 约 +277.03（0 成交，30 条记录全 HOLD）；cna 约 +331.72（0 成交，26 条记录全 HOLD，熔断 09:44 到期）。误杀 2 条 / 2 标的（英伟达 +15.6%、东信和平 +9.0%）：us 英伟达纯评审标准拦截已自动落地 **R40**（us 专用：空头排列遇财报/板块级催化二次复核，条目 39→40，索引句 R1~R40）；东信和平属 F 熔断（R39 交易/资金参数）⏳ 待人工确认。参数未调整；非周六未做周度对账。明细见 `logs/2026-12-18-复盘审计日志.md`。"
lines = t.splitlines()
idx = [i for i, l in enumerate(lines) if l.startswith("- 2026-12-17 周四：")]
assert len(idx) == 1, idx
lines[idx[0]] = new
open(p, "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")
print("ok", idx[0])
