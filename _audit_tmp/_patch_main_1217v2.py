# -*- coding: utf-8 -*-
p = open(r"C:\Users\49928\WorkBuddy\2026-09-30-19-04-40\_audit_tmp\main_prompt_1217_now.txt", encoding="utf-8").read()
old = "；交易/资金参数与服务端代码改动仍只出建议（2026-11-13 起经用户逐项拍板后可落地）。"
new = "；交易/资金参数自 2026-12-17 起由收盘复盘任务按白名单自助回测后直接上线（脚本 _apply_params.py，无需人工确认，见复盘任务[参数自助调优]），服务端代码改动仍只出建议。"
assert p.count(old) == 1, p.count(old)
out = p.replace(old, new)
open(r"C:\Users\49928\WorkBuddy\2026-09-30-19-04-40\_audit_tmp\main_prompt_1217_v2.txt", "w", encoding="utf-8").write(out)
print("len", len(out), "delta", len(out) - len(p))
i = out.find("交易/资金参数自 2026-12-17")
print(repr(out[i-45:i+145]))
