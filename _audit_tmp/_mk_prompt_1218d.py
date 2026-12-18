# -*- coding: utf-8 -*-
"""构造 R41 落地后的 prompt：只插 R41、改索引句、追加落规历史，其余逐字不动。"""
import sqlite3, difflib

DB = r"C:\Users\49928\.workbuddy\workbuddy.db"
AID = "deb162ad-69ed-4e1c-9c8e-13f83310c160"
c = sqlite3.connect(DB)
p = c.execute("select prompt from automations where id=?", (AID,)).fetchone()[0]
open("_audit_tmp/_prompt_before_1218d.txt", "w", encoding="utf-8", newline="\n").write(p)

R41 = (
    "- **R41 R24 双豁免的涨幅上限（2026-12-18 生效，收盘复盘自动落地；只收紧豁免，不改 R24 门槛 16%）**："
    "近 20 个交易日累计涨幅 **>25%** 的买入候选（含加仓），R24 的两项豁免（① 当日 pct∈[+2%,+5%) 且量比≥1.2；"
    "② R9 行业催化且量比≥1.5）一律失效，按 R24 触发处理。\n"
    "  · 触发条件：近 20 日累计涨幅 >25%，无论当日涨幅、量比、催化、分量或 delta 如何。\n"
    "  · 判定动作：一律 HOLD，note 写「涨幅透支：近20日已涨X%>25%，R24双豁免失效」并附 "
    "`【R24涨幅透支:20日+X% 豁免失效(R41)】`；不得以双确认、行业催化、delta≥2.5 或 R1 达标推翻；"
    "R1/R4/R5/R24 其余口径不变。\n"
    "  · 来源证据：2026-11-27~12-07 R24 豁免买入且近20日涨幅 >25% 的 6 笔（5 只标的：石头科技、杭州解百、"
    "乐鑫科技×2、大港股份、东华软件），T+1 均值 -5.2%、T+3 -9.3%、T+5 -11.0%，T+5 胜率 1/6（17%）；"
    "对照 ≤25% 的 1 笔（山西汾酒）T+5 -2.3%。\n"
)

anchor = "- 上述 R1~R40 来源于被否误杀归因："
assert p.count(anchor) == 1
new = p.replace(anchor, R41 + "- 上述 R1~R41 来源于被否误杀归因：", 1)
assert new.count("R1~R40") == 0 and new.count("R1~R41") == 1

tail_old = "2026-12-18 自动落地 R40（空头排列遇财报/板块级催化的二次复核，来源为 us 英伟达被否后 +15.6% 误杀 1 例）。**"
tail_new = ("2026-12-18 自动落地 R40（空头排列遇财报/板块级催化的二次复核，来源为 us 英伟达被否后 +15.6% 误杀 1 例）；"
            "同日自动落地 R41（R24 双豁免的涨幅上限，来源为 6 笔近20日>25% 豁免买入 T+5 均值 -11.0%、胜率 17%）。**")
assert new.count(tail_old) == 1
new = new.replace(tail_old, tail_new, 1)
open("_audit_tmp/_prompt_after_1218d.txt", "w", encoding="utf-8", newline="\n").write(new)

print("len before/after", len(p), len(new))
sm = difflib.SequenceMatcher(None, p, new, autojunk=False)
for tag, i1, i2, j1, j2 in sm.get_opcodes():
    if tag != "equal":
        print(tag, i1, i2, "->", len(new[j1:j2]), "chars:", repr(new[j1:j2][:80]))
for chk in ("R41 R24 双豁免", "R1~R41", "R1~R40"):
    print(chk, new.count(chk))
