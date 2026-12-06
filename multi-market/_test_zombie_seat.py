# -*- coding: utf-8 -*-
"""A4 满席「僵尸仓」腾位复核（2026-12-05，用户拍板 4a）。

背景：us 12-01~12-04 连续 4 个交易日零换手——8/8 满席 + 队列有买入候选在等席位，
而 swapGate 必须先有一张「已批且将清仓的 SELL」才放行买入，没有任何持仓被送去评审，
就永远等不到那张 SELL。IBM 12-02 被否后 +10.7%。

本机制只负责「把 权重>20% 且近 5 日零成交 的持仓送进评审队列」，不自动下单：
  ① 满席（shares>0 持仓数 >= maxHold）；② 队列有 waiting 买入候选；
  ③ 目标持仓权重 > zombiePosPct(20) 且近 zombieIdleDays(5) 自然日零成交；
  ④ zombieGapH(24h) 冷却、每轮最多 zombieMaxPerScan(1) 条、60 分钟评审冷却不重复送评；
  ⑤ 队列满 6 席时挤掉分数最低的普通 waiting（forced/approved 不动）。
回退：/api/config 推 {"config":{"useZombieSeat":false}}。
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


server.run_council = lambda s, item, code, **kw: {
    "verdict": "观望", "score": 0, "agree": 0, "oppose": 0, "abstain": 3,
    "veto": "", "votes": []}
server.current_price = lambda s, item: 10.0


def mk_state(n_hold=8, max_hold=8, weight_pct=20.2, pending=None, trades=None,
             cash=60000.0, price=10.0, shares=500):
    """默认：8 只等权持仓（各 500 股 @10 = 5,000 元）+ 现金 60,000 → 总 100,000，
    单票权重 5%。要造 20%+ 就用 set_weight 放大（同时把现金调回去，保持总资产不变）。"""
    server.set_account("us")
    s = server.default_state("us")
    s["priceMode"] = "test"
    s["config"]["maxHold"] = max_hold
    s["config"]["sigScore"] = 99          # 关掉常规信号入队
    s["config"]["reReviewPct"] = 0        # 关掉浮亏强制复核
    s["cash"] = cash
    s["holdings"] = []
    s["pool"] = []
    for i in range(n_hold):
        code = "usZ%d" % i
        sh = shares
        s["holdings"].append({"code": code, "name": "僵尸%d" % i, "shares": sh,
                              "cost": price, "price": price})
        s["pool"].append({"name": "僵尸%d" % i, "code": code})
    s["poolQuote"] = {h["code"]: {"price": price} for h in s["holdings"]}
    s["signals"] = {h["code"]: {"delta": 0, "notes": []} for h in s["holdings"]}
    s["trades"] = trades or []
    s["pendingReview"] = pending if pending is not None else []
    s["reviewed"] = {}
    return s


def buy_waiting(code="usIBM", delta=2.7):
    return {"code": code, "name": "IBM", "direction": "买入", "score": 3, "delta": delta,
            "reason": "综合信号", "time": server.now_str(), "queuedAt": server.now_str(),
            "px": 100.0, "state": "waiting"}


def zombies(s):
    return [p for p in (s.get("pendingReview") or []) if p.get("zombie")]


def run(s):
    engine.enqueue_review_candidates(s, [])
    return s


def set_weight(s, idx, pct):
    """把第 idx 只持仓的权重调到 pct，同时把现金调回去，保持总资产不变。"""
    total = s["cash"] + sum(h["price"] * h["shares"] for h in s["holdings"])
    s["holdings"][idx]["shares"] = int(total * pct / 100.0 / s["holdings"][idx]["price"])
    mv = sum(h["price"] * h["shares"] for h in s["holdings"])
    s["cash"] = total - mv
    return s


print("一、四个触发条件同时成立才入队")
s = mk_state(pending=[buy_waiting()])
set_weight(s, 0, 20.2)
run(s)
chk("满席+有需求+权重20.2%+零成交 → 入队 1 条", len(zombies(s)) == 1)
z = zombies(s)[0]
chk("方向为卖出", z.get("direction") == "卖出")
chk("forced=True（不被抢位、执行端按清仓口径）", z.get("forced") is True)
chk("reason 写明权重与零成交天数", "权重20.2%" in (z.get("reason") or "") and "零成交" in (z.get("reason") or ""))

s = mk_state(pending=[buy_waiting()])
set_weight(s, 0, 20.2)
s["config"]["useZombieSeat"] = False
run(s)
chk("总开关关闭 → 不入队（回退可用）", len(zombies(s)) == 0)

s = mk_state(pending=[])
set_weight(s, 0, 20.2)
run(s)
chk("队列无 waiting 买入候选（无席位需求）→ 不入队", len(zombies(s)) == 0)

s = mk_state(n_hold=7, max_hold=8, pending=[buy_waiting()])
set_weight(s, 0, 20.2)
run(s)
chk("未满席（7/8）→ 不入队", len(zombies(s)) == 0)

s = mk_state(pending=[buy_waiting()])
set_weight(s, 0, 19.5)
run(s)
chk("权重 19.5% ≤ 20% → 不入队", len(zombies(s)) == 0)

print("二、零换手判定")
s = mk_state(pending=[buy_waiting()])
set_weight(s, 0, 20.2)
s["trades"] = [{"code": "usZ0", "name": "僵尸0", "side": "买入", "qty": 100,
                "price": 10.0, "time": (datetime.now() - timedelta(days=2)).strftime("%Y-%m-%d %H:%M:%S")}]
run(s)
chk("2 日前有成交 → 不算僵尸仓", len(zombies(s)) == 0)

s = mk_state(pending=[buy_waiting()])
set_weight(s, 0, 20.2)
s["trades"] = [{"code": "usZ0", "name": "僵尸0", "side": "买入", "qty": 100,
                "price": 10.0, "time": (datetime.now() - timedelta(days=6)).strftime("%Y-%m-%d %H:%M:%S")}]
run(s)
chk("6 日前有成交（超出 5 日窗口）→ 入队", len(zombies(s)) == 1)

s = mk_state(pending=[buy_waiting()])
set_weight(s, 0, 20.2)
s["trades"] = [{"code": "USZ0", "name": "僵尸0", "side": "买入", "qty": 100,
                "price": 10.0, "time": (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")}]
run(s)
chk("成交 code 大小写不同也识别（美股大写）", len(zombies(s)) == 0)

print("三、冷却与配额")
s = mk_state(pending=[buy_waiting()])
set_weight(s, 0, 20.2)
set_weight(s, 1, 21.0)
run(s)
chk("两只都超 20% → 每轮只入队 1 条（配额）", len(zombies(s)) == 1)
chk("优先权重最大的那只", zombies(s)[0].get("code") == "usZ1")

s = mk_state(pending=[buy_waiting()])
set_weight(s, 0, 20.2)
run(s)
n1 = len(zombies(s))
s["pendingReview"] = [p for p in s["pendingReview"] if not p.get("zombie")]
run(s)
chk("24h 冷却内不重复入队", n1 == 1 and len(zombies(s)) == 0)

s = mk_state(pending=[buy_waiting()])
set_weight(s, 0, 20.2)
s["zombieReviewed"] = {"usz0": (datetime.now() - timedelta(hours=30)).strftime("%Y-%m-%d %H:%M:%S")}
run(s)
chk("冷却过期（30h）→ 重新入队", len(zombies(s)) == 1)

s = mk_state(pending=[buy_waiting()])
set_weight(s, 0, 20.2)
s["reviewed"] = {"usz0": server.now_str()}
run(s)
chk("60 分钟评审冷却未过 → 不送评", len(zombies(s)) == 0)

s = mk_state(pending=[buy_waiting()])
set_weight(s, 0, 20.2)
s["pendingReview"].append({"code": "usZ0", "name": "僵尸0", "direction": "卖出", "score": 0,
                           "delta": 0, "state": "approved", "forced": True,
                           "queuedAt": server.now_str(), "time": server.now_str()})
run(s)
chk("该票已在队列（approved）→ 不重复入队", len(zombies(s)) == 0)

print("四、队列满 6 席时挤占低分普通候选")
s = mk_state(pending=[buy_waiting()])
set_weight(s, 0, 20.2)
for i in range(4):
    s["pendingReview"].append({"code": "usW%d" % i, "name": "普通%d" % i, "direction": "买入",
                               "score": i, "delta": 1.0 + i * 0.1, "state": "waiting",
                               "queuedAt": server.now_str(), "time": server.now_str()})
s["pendingReview"].append({"code": "usF", "name": "强制票", "direction": "卖出", "score": 0,
                           "delta": 0, "state": "waiting", "forced": True,
                           "queuedAt": server.now_str(), "time": server.now_str()})
run(s)
chk("满 6 席仍能入队（挤掉 1 条）", len(zombies(s)) == 1)
chk("队列仍是 6 席", len(s["pendingReview"]) == 6)
chk("被挤掉的是分数最低的普通候选 usW0",
    not any(p.get("code") == "usW0" for p in s["pendingReview"]))
chk("forced 候选未被挤掉", any(p.get("code") == "usF" for p in s["pendingReview"]))

print("五、入队后评审出 SELL → 执行端按清仓腾位处理")
s = mk_state(pending=[buy_waiting()])
set_weight(s, 0, 20.2)
run(s)
z = zombies(s)[0]
z["state"] = "approved"
z["review"] = {"verdict": "SELL", "note": "R31 满席腾位：权重20.2%、近5日零成交【R15清仓腾位:僵尸0 1000股】"}
chk("_is_clear_sell 判定为清仓腾位", server.sim_council._is_clear_sell(z) is True)
chk("_approved_clear_sell_pending 为真（swapGate 可放行买入）",
    server.sim_council._approved_clear_sell_pending(s) is True)

z2 = dict(z)
z2["review"] = {"verdict": "HOLD", "note": "R31 豁免：多头排列未破【R31豁免:分量4】"}
chk("评审 HOLD → 不算清仓腾位", server.sim_council._is_clear_sell(z2) is False)

z3 = dict(z)
z3["review"] = {"verdict": "SELL", "note": "R23 减半【R23减半:累-2.5%】"}
chk("带【R23减半】标记仍只卖一半（既有语义不被覆盖）",
    server.sim_council._is_clear_sell(z3) is False)

print("六、既有参数未被改动")
s = mk_state(pending=[buy_waiting()])
before = {k: s["config"].get(k) for k in ("maxHold", "maxPosPct", "trimPct", "trimTargetPct",
                                           "stopLossPct", "minBuyAmount", "reviewTTLHours")}
set_weight(s, 0, 20.2)
run(s)
after = {k: s["config"].get(k) for k in before}
chk("入队不改动任何既有配置键", before == after)
chk("未新增任何 trades（不自动下单）", len(s.get("trades") or []) == 0)
chk("未改动 holdings 股数", sum(h["shares"] for h in s["holdings"]) > 0 and
    all(h["shares"] > 0 for h in s["holdings"]))

print("\n== zombieSeat 测试：%d PASS / %d FAIL" % (_passed, _failed))
sys.exit(1 if _failed else 0)
