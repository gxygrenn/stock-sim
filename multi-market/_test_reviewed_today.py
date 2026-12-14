# -*- coding: utf-8 -*-
"""专项验证 daily_facts 的 reviewedToday 口径（进程内，不碰真实网络/存档）。

2026-12-14 修：TTL/保质期作废也会写 s["reviewed"]（冷却用途），旧口径按 reviewed 过滤
当天时间戳，会把「作废」算成「今日已评审」。改为只取 reviewLog 里当天有 verdict 的 code。
覆盖 4 个分支：作废不算评审 / 真实评审要算 / 跨天评审不算 / 冷却字段 reviewed 不受影响。
"""
import os
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sim_engine  # noqa: E402

TODAY = datetime.now().strftime("%Y-%m-%d")
YESTERDAY = "2026-12-13"


def base_state():
    return {
        "cash": 10000.0, "initCapital": 100000.0, "holdings": [], "trades": [],
        "news": [], "poolQuote": {}, "history": [], "config": {},
        "pendingReview": [], "council": [], "priceMode": "close",
        "expiredReviews": [], "reviewed": {}, "reviewLog": [],
    }


# 1. 只有作废、没有 reviewLog 记录 -> reviewedToday 必须为空
s = base_state()
s["reviewed"] = {"usdis": TODAY + " 09:04:19"}
s["expiredReviews"] = [{"code": "usDIS", "name": "迪士尼", "why": "TTL 超时未评审",
                        "time": TODAY + " 09:04:19"}]
f = sim_engine.daily_facts(s)
assert f["reviewedToday"] == [], "作废不得计入今日已评审，实际 %r" % f["reviewedToday"]

# 2. 真实评审（reviewLog 当天有记录）-> 必须计入，且 code 统一小写
s = base_state()
s["reviewed"] = {"usdis": TODAY + " 14:00:00", "uspdd": TODAY + " 14:00:01"}
s["reviewLog"] = [
    {"code": "usDIS", "name": "迪士尼", "verdict": "HOLD", "reviewedAt": TODAY + " 14:00:00"},
    {"code": "usPDD", "name": "拼多多", "verdict": "HOLD", "reviewedAt": TODAY + " 14:00:01"},
]
f = sim_engine.daily_facts(s)
codes = [x["code"] for x in f["reviewedToday"]]
assert codes == ["usdis", "uspdd"], "真实评审必须计入，实际 %r" % codes

# 3. 跨天评审不计入今天
s = base_state()
s["reviewLog"] = [{"code": "usCSCO", "verdict": "HOLD", "reviewedAt": YESTERDAY + " 08:48:25"}]
f = sim_engine.daily_facts(s)
assert f["reviewedToday"] == [], "跨天评审不得计入今日，实际 %r" % f["reviewedToday"]

# 4. 冷却字段 reviewed 原样保留（作废仍要记冷却，避免信号立刻塞回）
s = base_state()
s["reviewed"] = {"usdis": TODAY + " 09:04:19"}
f = sim_engine.daily_facts(s)
assert f["reviewed"] == {"usdis": TODAY + " 09:04:19"}, "冷却字段不得被改动，实际 %r" % f["reviewed"]

# 5. 同日多次评审同一 code -> 去重，只留最后一次时间戳
s = base_state()
s["reviewLog"] = [
    {"code": "sh600570", "verdict": "HOLD", "reviewedAt": TODAY + " 10:00:00"},
    {"code": "sh600570", "verdict": "BUY", "reviewedAt": TODAY + " 14:00:00"},
]
f = sim_engine.daily_facts(s)
assert len(f["reviewedToday"]) == 1, "同 code 需去重，实际 %r" % f["reviewedToday"]
assert f["reviewedToday"][0]["time"] == TODAY + " 14:00:00", "应保留最后一次评审时间"

print("OK reviewedToday 口径 5/5")
