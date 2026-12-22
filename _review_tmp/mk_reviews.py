# -*- coding: utf-8 -*-
import json

items = [
 dict(account="us", code="usNET", verdict="HOLD", confidence=62, action="watch", ruleSet="R-set-v32",
  metrics=dict(delta=4.4, r1=["多头排列", "相对强度高", "20日新高", "阳线突破"], r1Count=4, volRatio=0.60, ret20=45, pct=6.2),
  note="delta4.4、R1 命中多头排列+相对强度高+20日新高+阳线突破 4 项，技术面达标；惟近20日累计 +45% >35%，R41 双豁免一律失效，按 R24 涨幅透支 HOLD（当日 +6.2% 不在 [+2%,+5%) 区间且量比0.60<1.2）。另当日已买1/1，同日限买已用。复核阈值：20日涨幅回落至≤35% 后复评。【R1命中:多头排列+相对强度高+20日新高+阳线突破】【R24涨幅透支:20日+45% 豁免失效(R41)】【同日限买已用】"),
 dict(account="us", code="usCSCO", verdict="HOLD", confidence=62, action="watch", ruleSet="R-set-v32",
  metrics=dict(delta=3.9, r1=["多头排列", "相对强度高"], r1Count=2, volRatio=0.76, ret20=45, pct=0.4),
  note="delta3.9、R1 命中多头排列+相对强度高 2 项达标；惟近20日累计 +45% >35%，R41 双豁免一律失效，按 R24 涨幅透支 HOLD（当日 +0.4% 无动能、量比0.76<1.2）。另当日已买1/1，同日限买已用。复核阈值：20日涨幅回落至≤35% 后复评。【R1命中:多头排列+相对强度高】【R24涨幅透支:20日+45% 豁免失效(R41)】【同日限买已用】"),
 dict(account="us", code="usSHOP", verdict="HOLD", confidence=62, action="watch", ruleSet="R-set-v32",
  metrics=dict(delta=3.9, r1=["相对强度高", "20日新高", "阳线突破"], r1Count=3, volRatio=0.96, ret20=40, pct=4.8),
  note="delta3.9、R1 命中相对强度高+20日新高+阳线突破 3 项达标；惟近20日累计 +40% >35%，R41 双豁免一律失效（当日 +4.8% 虽在 [+2%,+5%) 但量比0.96<1.2，不构成双确认），按 R24 涨幅透支 HOLD。另当日已买1/1，同日限买已用。复核阈值：20日涨幅回落至≤35% 且量比≥1.2 双确认后复评。【R1命中:相对强度高+20日新高+阳线突破】【R24涨幅透支:20日+40% 豁免失效(R41)】【同日限买已用】"),
 dict(account="us", code="usIBM", verdict="HOLD", confidence=62, action="watch", ruleSet="R-set-v32",
  metrics=dict(delta=3.4, r1=["多头排列", "相对强度高"], r1Count=2, volRatio=0.57, ret20=25, pct=1.8),
  note="delta3.4、R1 命中多头排列+相对强度高 2 项达标；惟近20日累计 +25% ≥25% 且当日 +1.8% 不在 [+2%,+5%)、量比0.57<1.2，25~35% 区间双确认豁免不成立（R43），R24 涨幅透支触发 HOLD。另当日已买1/1，同日限买已用。复核阈值：20日涨幅<25%，或当日 pct∈[+2%,+5%) 且量比≥1.2 双确认后复评。【R1命中:多头排列+相对强度高】【R24涨幅透支:20日+25% 当日+1.8% 量比0.57】【同日限买已用】"),
 dict(account="us", code="usAVGO", verdict="HOLD", confidence=62, action="watch", ruleSet="R-set-v32",
  metrics=dict(delta=2.9, r1=["相对强度高", "20日新高", "阳线突破"], r1Count=3, volRatio=0.58, ret20=31, pct=2.4),
  note="delta2.9、R1 命中相对强度高+20日新高+阳线突破 3 项达标；近20日 +31% ∈25~35%（R43 需双确认才可豁免）而当日 +2.4% 量比仅 0.58<1.2，双确认不成立，R24 涨幅透支触发，加仓提案 HOLD。已持仓累+4.35%，未及止盈 8%、未达 R11 临界 6%，现价高于均价非浮亏加仓，继续持有。另当日已买1/1，同日限买已用。下一轮复核阈值：累破8%按R10止盈，或 R24 双确认成立。【R22持仓:累+4.35%/日+2.4%/分量3】【R1命中:相对强度高+20日新高+阳线突破】【R24涨幅透支:20日+31% 当日+2.4% 量比0.58】【同日限买已用】"),
 dict(account="us", code="usPLTR", verdict="HOLD", confidence=62, action="watch", ruleSet="R-set-v32",
  metrics=dict(delta=2.9, r1=["相对强度高", "20日新高", "阳线突破"], r1Count=3, volRatio=0.98, ret20=44, pct=1.4),
  note="delta2.9、R1 命中相对强度高+20日新高+阳线突破 3 项达标；惟近20日累计 +44% >35%，R41 双豁免一律失效，按 R24 涨幅透支 HOLD（当日 +1.4% 无动能、量比0.98<1.2）。另当日已买1/1，同日限买已用。复核阈值：20日涨幅回落至≤35% 后复评。【R1命中:相对强度高+20日新高+阳线突破】【R24涨幅透支:20日+44% 豁免失效(R41)】【同日限买已用】"),
]
with open("_reviews.json", "w", encoding="utf-8") as f:
    json.dump(items, f, ensure_ascii=False, indent=1)
print("written", len(items))
