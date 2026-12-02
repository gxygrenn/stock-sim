# -*- coding: utf-8 -*-
"""A2 兑现 note 里的「待…再复核」承诺（2026-12-02，用户拍板）。

背景：11-30 cnc 杭州解百 11:01 HOLD 时写「待回撤或放量再复核」，13:06 全市场量比
升到 1.24（cna 同轮买入该票，收 +6.19%），cnc 却未获重评——写进 note 的复核承诺
不进队列，等于空头支票。现在：HOLD + note 含承诺 → server.register_recheck 登记
→ 下一轮 scan 由 enqueue_review_candidates 强行入队（不看 delta 门槛），
一次性、6h 有效、每轮最多 2 条、队列满 6 席不挤占。
"""
import os, sys
from datetime import datetime, timedelta
os.environ["NO_WORKER"] = "1"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server

engine = server.sim_engine

_passed = 0
_failed = 0


def chk(name, cond):
    global _passed, _failed
    if cond:
        _passed += 1
        print("  PASS  %s" % name)
    else:
        _failed += 1
        print("  FAIL  %s" % name)


# 初审评议是 advisory，为省时间打桩成「观望」
server.run_council = lambda s, item, code, **kw: {
    "verdict": "观望", "score": 0, "agree": 0, "oppose": 0, "abstain": 3,
    "veto": "", "votes": []}
server.current_price = lambda s, item: 10.0


def mk_state(codes=("sh601010",), delta=1.2, pending=None):
    server.set_account("cn_conservative")
    s = server.default_state("cn_conservative")
    s["priceMode"] = "test"
    s["config"]["maxHold"] = 12
    s["config"]["sigScore"] = 4          # 1.2 < 4，正常路径绝不会入队
    s["config"]["buySigFloor"] = -6
    s["holdings"] = []
    s["cash"] = 100000.0
    s["pool"] = [{"name": "测试%d" % i, "code": c} for i, c in enumerate(codes)]
    s["poolQuote"] = {c: {"price": 10.0} for c in codes}
    s["signals"] = {c: {"delta": delta, "notes": ["弱信号"]} for c in codes}
    s["pendingReview"] = pending or []
    return s


print("一、register_recheck：只认「再复核」类承诺")
s = mk_state()
chk("含「待回撤或放量再复核」→ 登记",
    server.register_recheck(s, "sh601010", "测试0", "HOLD，待回撤或放量再复核（现价 10.0）"))
chk("名单里有该票", "sh601010" in (s.get("recheck") or {}))
chk("登记了条件原文",
    "再复核" in ((s["recheck"]["sh601010"].get("cond") or "")))
s2 = mk_state()
chk("普通 HOLD 理由 → 不登记",
    not server.register_recheck(s2, "sh601010", "测试0", "R1 命中 2 项但量比不足，HOLD"))
chk("BUY 结论不登记（调用方只在 HOLD 时调用，这里测正则本身）",
    not server.register_recheck(mk_state(), "", "x", "待放量再复核"))
s3 = mk_state()
chk("「下一轮复核」也算承诺",
    server.register_recheck(s3, "sh601010", "测试0", "先观察，下一轮复核量比"))

print("二、下一轮 scan：delta 1.2 远低于门槛，仍被强行入队（一次性）")
s = mk_state()
server.register_recheck(s, "sh601010", "测试0", "HOLD，待回撤或放量再复核")
engine.enqueue_review_candidates(s, [])
pend = s["pendingReview"]
chk("入队成功", len(pend) == 1 and pend[0]["code"] == "sh601010")
chk("理由标注「承诺复核」", (pend[0].get("reason") or "").startswith("承诺复核"))
chk("入队后名单清空（不会反复刷）", "sh601010" not in (s.get("recheck") or {}))

print("三、再跑一轮：不再重复入队")
n_before = len(s["pendingReview"])
engine.enqueue_review_candidates(s, [])
chk("队列长度不变", len(s["pendingReview"]) == n_before)

print("四、超过 recheckMaxH（默认 6h）→ 作废")
s = mk_state()
s["recheck"] = {"sh601010": {"name": "测试0", "cond": "待再复核",
                            "at": (datetime.now() - timedelta(hours=7)).strftime("%Y-%m-%d %H:%M:%S")}}
engine.enqueue_review_candidates(s, [])
chk("未入队", len(s["pendingReview"]) == 0)
chk("名单被清掉", "sh601010" not in (s.get("recheck") or {}))

print("五、评审冷却中（60 分钟内评过）→ 顺延，不丢承诺")
s = mk_state()
server.register_recheck(s, "sh601010", "测试0", "待放量再复核")
s["reviewed"] = {"sh601010": server.now_str()}
engine.enqueue_review_candidates(s, [])
chk("本轮未入队", len(s["pendingReview"]) == 0)
chk("名单保留待下轮", "sh601010" in (s.get("recheck") or {}))

print("六、队列满 6 席 → 不挤占，保留承诺")
s = mk_state()
server.register_recheck(s, "sh601010", "测试0", "待放量再复核")
s["pendingReview"] = [{"code": "sh60010%d" % i, "name": "占位%d" % i, "direction": "买入",
                       "state": "waiting", "delta": 1, "queuedAt": server.now_str()}
                      for i in range(6)]
engine.enqueue_review_candidates(s, [])
chk("队列仍 6 条", len(s["pendingReview"]) == 6)
chk("承诺保留", "sh601010" in (s.get("recheck") or {}))

print("七、每轮最多 recheckMaxPerScan（默认 2）条")
codes = ("sh601010", "sh601011", "sh601012")
s = mk_state(codes=codes)
for c in codes:
    server.register_recheck(s, c, "测试", "待放量再复核")
engine.enqueue_review_candidates(s, [])
chk("只入队 2 条", len(s["pendingReview"]) == 2)
chk("还剩 1 条待下轮", len(s.get("recheck") or {}) == 1)

print("八、票已出池 → 承诺作废，不留死条目")
s = mk_state()
s["recheck"] = {"sh699999": {"name": "已出池", "cond": "待再复核", "at": server.now_str()}}
engine.enqueue_review_candidates(s, [])
chk("未入队", len(s["pendingReview"]) == 0)
chk("死条目被清", "sh699999" not in (s.get("recheck") or {}))

print("九、美股大写代码（usIBM）大小写不一致时也只入队一次")
s = mk_state(codes=("usIBM",), delta=1.5)
server.register_recheck(s, "usIBM", "IBM", "待放量再复核")
engine.enqueue_review_candidates(s, [])
chk("入队 1 条", len(s["pendingReview"]) == 1)
chk("名单清空（大小写比较已降级）", "usibm" not in (s.get("recheck") or {}))
engine.enqueue_review_candidates(s, [])
chk("下一轮不重复", len(s["pendingReview"]) == 1)

print("\n结果：%d 通过，%d 失败" % (_passed, _failed))
sys.exit(1 if _failed else 0)
