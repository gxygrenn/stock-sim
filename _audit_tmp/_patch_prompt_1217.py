# -*- coding: utf-8 -*-
import difflib

ROOT = r"C:\Users\49928\WorkBuddy\2026-09-30-19-04-40\_audit_tmp"
src = open(ROOT + r"\main_prompt_cur_K8uZ7j.txt", encoding="utf-8").read()
reps = [
    ("（a）累计浮盈 ≥ takeProfitPct（2026-11-04 起三账户均为 **8%**）；（b）浮盈 >0 且距历史峰值回撤 ≥ trailPct（美股/稳健 **5%**、激进 **6%**）。",
     "（a）累计浮盈 ≥ takeProfitPct（2026-12-17 起 A 股两户 **20%**、us **8%**，以服务端 config 为准）；（b）浮盈 >0 且距历史峰值回撤 ≥ trailPct（三账户均 **5%**，以服务端 config 为准）。"),
    ("可改 HOLD 并写明理由，但下一轮浮盈 ≥12% 必须无条件落袋。",
     "可改 HOLD 并写明理由，但下一轮浮盈 ≥ takeProfitPct 必须无条件落袋。"),
    ("累计浮盈 ≥ takeProfitPct − 2pp（三账户 takeProfitPct 均为 8%，即浮盈 ≥6%）",
     "累计浮盈 ≥ takeProfitPct − 2pp（2026-12-17 起 A 股两户 takeProfitPct 20%，即浮盈 ≥18%；us 8% 即浮盈 ≥6%）"),
    ("**中性档／进攻档** = maxTotalPos（us／cnc 92%、cna 98%）",
     "**中性档／进攻档** = maxTotalPos（us／cnc 92%、cna 80%）"),
    ("③ 持仓亏损统一交给 check_stops：stopLossPct（cnc -6%、cna -8%）硬止损 + 移动止盈（trailPct=5、trailArmPct=5）+ 目标止盈 +8% 分批卖一半（takeProfitSellFrac=0.5），剩余仓位跟峰值回撤 5% 移动止盈；",
     "③ 持仓亏损统一交给 check_stops：stopLossPct（cnc -6%、cna -8%）硬止损 + 移动止盈（trailPct=5、trailArmPct=0，2026-12-17 起仅在浮盈时生效，峰值曾达 5% 后跌回成本不再触发）+ 目标止盈 +20% 分批卖一半（takeProfitSellFrac=0.5，2026-12-17 由 8% 上调），剩余仓位跟峰值回撤 5% 移动止盈；"),
    ("否则 HOLD。\n- **R37 快讯卖出须有技术面确认",
     "否则 HOLD。**2026-12-17 参数网格回测（11-17~12-17 两户 28 个买入批次）落地：takeProfitPct 8→20、trailArmPct 5→0，stopLossPct（cnc -6%、cna -8%）、trailPct 5、takeProfitSellFrac 0.5 不变；R10/R11 阈值同步按新 config。**\n- **R37 快讯卖出须有技术面确认"),
]
out = src
for a, b in reps:
    n = out.count(a)
    print("count", n, a[:40])
    assert n == 1, a
    out = out.replace(a, b)
open(ROOT + r"\main_prompt_1217.txt", "w", encoding="utf-8").write(out)
print("len", len(out))
for l in difflib.unified_diff(src.split("\n"), out.split("\n"), lineterm="", n=0):
    print(l[:300])
