# -*- coding: utf-8 -*-
"""2026-12-22：日K清洗 + 摘要新字段（20日基期 / ATR / 结构化上次评审 / 快讯不可得）测试。"""
import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "multi-market"))
os.environ["NO_WORKER"] = "1"
import server  # noqa: E402
import _intraday as I  # noqa: E402
import _manifest as MF  # noqa: E402

_p = _f = 0


def chk(name, cond, extra=""):
    global _p, _f
    if cond:
        _p += 1
        print("  PASS  %s" % name)
    else:
        _f += 1
        print("  FAIL  %s %s" % (name, extra))


# 1) 日K 清洗
rows = [
    ["2026-12-01", 10.0, 11.0, 10.5, 9.5, 100.0],     # high 10.5 < close 11 → 抬到 11
    ["2026-12-02", 10.0, 9.0, 10.2, 9.8, 100.0],      # low 9.8 > close 9 → 压到 9
    ["2026-12-03", 0.0, 5.0, 5.0, 4.0, 100.0],        # open<=0 → 剔除
    ["2026-12-04", 5.0, -1.0, 5.0, 4.0, 100.0],       # close<=0 → 剔除
    ["2026-12-05", 5.0, 6.0, 6.5, 4.5, -100.0],       # 负量 → 0
    ["坏行"],
]
out = server._normalize_kline_rows(rows)
chk("坏行/非正价剔除，只剩 3 根", len(out) == 3, out)
chk("high 抬到 >= max(open,close)", out[0][3] == 11.0, out[0])
chk("low 压到 <= min(open,close) 且保留原 high", out[1][4] == 9.0 and out[1][3] == 10.2, out[1])
chk("负成交量置 0", out[2][5] == 0.0, out[2])
chk("输出仍为 (date,open,close,high,low,vol) 元组顺序",
    out[0][0] == "2026-12-01" and out[0][1] == 10.0 and out[0][2] == 11.0, out[0])

# 2) 摘要新字段（离线打桩，不联网）
TECH = {"ret20": 12.0, "pct": 1.5, "volRatio": 1.4, "bull": True, "newHigh20": True,
        "comps": ["多头排列", "相对强度高"], "last": 17.0, "stale": False,
        "dd20": -1.0, "atrPct": 2.5, "base": "2026-11-24"}
STATE = {
    "account": "us", "cash": 50000.0, "holdings": [], "trades": [],
    "config": {"buyPct": 20, "minBuyAmount": 300, "maxTotalPos": 92, "maxHold": 8,
               "sameDayBuyMax": 2, "stopLossPct": -6},
    "regime": {"tier": "neutral", "score": 0.1}, "lastScan": "2026-12-22 07:44:10",
    "scanErr": "新闻抓取失败: timeout",
    "pendingReview": [{"code": "usAAPL", "name": "苹果", "direction": "买入", "delta": 3.0,
                       "reason": "综合信号: 多头排列+1", "state": "waiting",
                       "queuedAt": "2026-12-22 07:30:00", "px": 17.0}],
    "reviewLog": [{"code": "usAAPL", "verdict": "HOLD", "reviewedAt": "2026-12-22 06:40:00",
                   "priceAtReview": 131.14, "metrics": {"delta": 4.4},
                   "note": "上一轮的自由文本不应被回放"}],
    "reviewed": {"usaapl": "2026-12-22 06:40:00"}, "news": [],
}
_orig_call, _orig_tech, _orig_trend, _orig_mcheck = I.call, I._tech, I._trend, MF.check
I.call = lambda path, payload=None, timeout=120: (200, STATE)
I._tech = lambda code: dict(TECH)
I._trend = lambda code: None
MF.check = lambda **kw: (None, [])
buf = io.StringIO()
try:
    with contextlib.redirect_stdout(buf):
        I.cycle(["us"], True)
finally:
    I.call, I._tech, I._trend, MF.check = _orig_call, _orig_tech, _orig_trend, _orig_mcheck
txt = buf.getvalue()
chk("摘要印 20日涨幅基期日", "20日+12%(基11-24)" in txt, txt)
chk("摘要印 ATR14%", "ATR2.5%" in txt, txt)
chk("摘要印结构化上次评审（不含 note 原文）",
    "[HOLD@131.14 δ4.4]" in txt and "自由文本" not in txt, txt)
chk("scanErr 时明确快讯不可得", "快讯不可得" in txt and "【快讯不可得:fetch_failed】" in txt, txt)
chk("预检带 R45/ATR 说明", "ATR2.5%" in txt and "R45" not in txt, txt)

print("\nround_summary: %d passed, %d failed" % (_p, _f))
sys.exit(1 if _f else 0)
