# -*- coding: utf-8 -*-
import sqlite3
DB = r"C:\Users\49928\.workbuddy\workbuddy.db"
OUT = r"C:\Users\49928\WorkBuddy\2026-09-30-19-04-40\_audit_tmp\_prompt_after_1218b.txt"
c = sqlite3.connect(DB)
p = c.execute("select prompt from automations where id='deb162ad-69ed-4e1c-9c8e-13f83310c160'").fetchone()[0]
open(r"C:\Users\49928\WorkBuddy\2026-09-30-19-04-40\_audit_tmp\_prompt_before_1218b.txt", "w", encoding="utf-8").write(p)

a_old = "熔断到期后首日仍按 R21 正常裁剪，不得以「补仓」为由放大单笔。"
a_new = ("熔断到期后首日仍按 R21 正常裁剪，不得以「补仓」为由放大单笔。"
         "连亏口径以摘要「账户熔断」行的连亏笔数为准（仅统计全仓离场且亏损≥1% 的终局事件，"
         "浮亏减半/超配减仓/R23 减半等部分减仓与 <1% 微亏不计）；"
         "熔断截止时刻落在当日收盘前 30 分钟内（A 股 14:30 后、美股为美东收盘前 30 分钟）时，"
         "当日最后一轮评审即按已解禁处理，不再顺延到次日首轮；"
         "熔断到期后的首轮评审，对冷却期内曾被熔断拦下且 note 已写明技术面达标"
         "（R1 达标且未被 R24/R35 等拦）的候选优先复核，不得再以熔断为由搁置。")
b_old = "**2026-12-18 自动落地 R40（空头排列遇财报/板块级催化的二次复核，来源为 us 英伟达被否后 +15.6% 误杀 1 例）。**"
b_new = ("**2026-12-18 自动落地 R40（空头排列遇财报/板块级催化的二次复核，来源为 us 英伟达被否后 +15.6% 误杀 1 例）；"
         "同日按用户授权自动修订 R39 熔断口径（连亏仅计全仓离场且亏损≥1% 的终局事件，部分减仓/微亏不计；"
         "到期落在收盘前 30 分钟内当日末轮按解禁；到期首轮优先复核已达标候选），并由 _risk.py 同步。**")
assert p.count(a_old) == 1, p.count(a_old)
assert p.count(b_old) == 1, p.count(b_old)
q = p.replace(a_old, a_new).replace(b_old, b_new)
assert len(q) > len(p) and q != p
open(OUT, "w", encoding="utf-8").write(q)
print("ok", len(p), "->", len(q))
