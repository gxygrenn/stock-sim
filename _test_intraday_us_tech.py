# -*- coding: utf-8 -*-
"""2026-12-18 新增：us 实时量比 + 业绩快讯标注 回归测试（离线打桩，不联网）。"""
import datetime
import _intraday as I

# --- 构造 30 根日K：最后日期 2026-12-16，收盘 100，成交量 100 ---
bars = []
d0 = datetime.date(2026, 11, 1)
for i in range(30):
    d = d0 + datetime.timedelta(days=i)
    bars.append((d.strftime("%Y-%m-%d"), 100.0, 100.0, 101.0, 99.0, 100.0))


class FakeSrv:
    @staticmethod
    def fetch_kline(code, n=30):
        return bars


I._SERVER = FakeSrv


def run(now_et, quote):
    I._TECH_CACHE.clear()
    I._QUOTE_CACHE.clear()
    I._live_quote = lambda code: quote
    I._et_now = lambda: now_et
    return I._tech("usTEST")


base_q = {"price": 110.0, "pre": 100.0, "pct": 10.0, "vol": 40.0, "ts": "2026-12-17 10:44:00"}
# 1. 盘中 10:45 ET：已开市 75 分钟，frac=75/390，量比=40/(100*75/390)=2.08
t = run(datetime.datetime(2026, 12, 17, 10, 45), base_q)
assert t["date"] == "2026-12-17" and t["stale"] is False, t
assert abs(t["volRatio"] - 40 / (100 * 75 / 390.0)) < 0.01, t
assert t["pct"] == 10.0 and abs(t["ret20"] - 10.0) < 1e-6, t   # 现价 110 代入
assert t["dd20"] == 0.0, t
# 2. 收盘后 16:30 ET：frac=1，量比=40/100=0.40
t = run(datetime.datetime(2026, 12, 17, 16, 30), base_q)
assert abs(t["volRatio"] - 0.4) < 1e-6 and t["stale"] is False, t
# 3. 次日盘前 09:00 ET（北京 22:00）：仍是上一场完整量比，可用
t = run(datetime.datetime(2026, 12, 18, 9, 0), base_q)
assert abs(t["volRatio"] - 0.4) < 1e-6 and t["stale"] is False, t
# 4. 次日盘中 11:00 ET 但行情仍是 12-17 的：滞后 >1 场，回退日K 并标 stale
t = run(datetime.datetime(2026, 12, 18, 11, 0), base_q)
assert t["stale"] is True and t["date"] == "2026-11-30", t
# 5. 实时行情取不到：回退日K，不抛异常
t = run(datetime.datetime(2026, 12, 17, 10, 45), None)
assert t["stale"] is True and t["date"] == "2026-11-30", t
# 6. 开盘前 20 分钟量比下限 0.05（9:31 → frac=0.05）
t = run(datetime.datetime(2026, 12, 17, 9, 31), base_q)
assert abs(t["volRatio"] - 40 / (100 * 0.05)) < 0.01, t

# --- 业绩快讯标注 ---
_now = [2.0]
I.hours_since = lambda ts: _now[0]
news = [
    {"time": "2026-12-15 05:30:00", "title": "甲骨文财报云收入超预期", "text": "甲骨文 财报 云收入超预期", "hits": ["甲骨文"]},
    {"time": "2026-12-15 05:30:00", "title": "甲骨文股价上涨", "text": "甲骨文股价上涨", "hits": ["甲骨文"]},
]
assert I._earnings_news({"name": "甲骨文"}, news[:1]) == "甲骨文财报云收入超预期"
assert I._earnings_news({"name": "甲骨文"}, news[1:]) is None
assert I._earnings_news({"name": "微软"}, news) is None
# 超过 24h 的快讯不标
_now[0] = 25.0
assert I._earnings_news({"name": "甲骨文"}, news[:1]) is None
print("OK 10/10")
