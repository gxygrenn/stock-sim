# -*- coding: utf-8 -*-
"""A1 单笔买入额按「总仓位剩余额度 × 0.8」裁剪（2026-12-02，用户拍板）。

背景：11-28 已让执行端按剩余额度裁剪（不再整批弃单），但裁剪值是「吃满」——
一笔把剩余额度用完，账户被顶死在档位上限，下一笔连最小下单额都不剩：
  11-25 cna 核电 δ3.9 因「买后越防守档」被否；
  11-26 cna 美的（约 7,905 元买后 83.8%）、石头（一手 13,784 元 > 剩余额度 4,414）双双零成交。
改为单笔预算 = min(现金×buyPct, 单票额度, 总仓位剩余额度×0.8, 现金×98%)，
0.8 是留给后续候选与价格波动的缓冲。
"""
import os, sys
os.environ["NO_WORKER"] = "1"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server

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


print("一、headroom_room 纯函数")
chk("默认 0.8 缓冲：91,000−69,000=23,000 → 18,400",
    abs(server.headroom_room(100000, 92, 69000, {}) - 18400) < 1e-6)
chk("headroomBuffer=1.0 回到旧口径 23,000",
    abs(server.headroom_room(100000, 92, 69000, {"headroomBuffer": 1.0}) - 23000) < 1e-6)
chk("headroomBuffer=0.5 → 11,500",
    abs(server.headroom_room(100000, 92, 69000, {"headroomBuffer": 0.5}) - 11500) < 1e-6)
chk("已越线（pos_mv > cap）→ 0，不返回负数",
    server.headroom_room(100000, 70, 80000, {}) == 0)
chk("非法缓冲值回落默认 0.8（字符串）",
    abs(server.headroom_room(100000, 92, 69000, {"headroomBuffer": "x"}) - 18400) < 1e-6)
chk("缓冲上限被夹到 1.0",
    abs(server.headroom_room(100000, 92, 69000, {"headroomBuffer": 5}) - 23000) < 1e-6)
chk("缓冲后跌破最小下单额、原始额度够一手 → 按原始额度买（1,100 而非 880）",
    abs(server.headroom_room(100000, 70, 68900, {"minBuyAmount": 1000}) - 1100) < 1e-6)
chk("原始额度本身就不够最小下单 → 仍按缓冲值（走弃单路径）",
    abs(server.headroom_room(100000, 70, 69500, {"minBuyAmount": 2000}) - 400) < 1e-6)


def mk_state(buf=None):
    """总资产 10 万：持仓 8.5 万（85%）+ 现金 1.5 万；中性档 cap 92 → 剩余 7,000。"""
    server.set_account("cn_conservative")
    s = server.default_state("cn_conservative")
    s["priceMode"] = "test"
    s["config"]["maxPosPct"] = 30        # 单票额度不成为约束
    s["config"]["buyPct"] = 50           # 15,000×50% = 7,500 也不成为约束
    s["config"]["maxHold"] = 12
    s["config"]["maxTotalPos"] = 92
    s["config"]["minBuyAmount"] = 2000
    s["config"]["headroomBuffer"] = 0.8 if buf is None else buf
    s["holdings"] = [{"name": "旧仓", "code": "sh600100", "shares": 8500,
                      "price": 10.0, "cost": 10.0, "pct": 0.0}]
    s["cash"] = 15000.0
    s["pool"] = [{"name": "新票", "code": "sh600200"}]
    s["poolQuote"] = {"sh600200": {"price": 100.0}, "sh600100": {"price": 10.0}}
    s["signals"] = {"sh600200": {"delta": 3, "notes": ["测试"]}}
    s["pendingReview"] = [{"code": "sh600200", "name": "新票", "direction": "买入",
                           "state": "approved", "px": 100.0,
                           "queuedAt": server.now_str(), "reviewedAt": server.now_str(),
                           "review": {"verdict": "BUY", "confidence": 70, "note": "测试"}}]
    return s


server.current_price = lambda s, item: 100.0
server.in_trading_hours = lambda now=None: True

print("二、执行端：剩余额度 7,000 → 预算 5,600，买 56 股（而不是 70 股吃满）")
s = mk_state()
server.execute_approved(s)
h = server.find_holding(s, "sh600200")
chk("成交 56 股", bool(h) and h["shares"] == 56)
chk("现金剩约 9,395（含 A 股佣金）", 9390 < s["cash"] < 9400)
chk("买后仓位 90.6%（未顶死 92% 上限）",
    abs((100000 - s["cash"]) / 100000 * 100 - 90.6) < 0.2)

print("三、headroomBuffer=1.0 回退 → 70 股（旧行为）")
s = mk_state(buf=1.0)
server.execute_approved(s)
h = server.find_holding(s, "sh600200")
chk("成交 70 股", bool(h) and h["shares"] == 70)

print("四、剩余额度本身不够最小下单额 → 弃单并写清原因")
s = mk_state()
s["holdings"][0]["shares"] = 9150         # 持仓 91,500 → 剩余额度 500（本身不够最小下单 2,000）
s["cash"] = 8500.0
server.execute_approved(s)
chk("未成交", server.find_holding(s, "sh600200") is None)
chk("出队并写入 expiredReviews（不留悬空 approved）",
    any(x.get("code") == "sh600200" for x in (s.get("expiredReviews") or [])))
chk("出队原因写明含缓冲口径",
    any("缓冲" in (x.get("why") or "") for x in (s.get("expiredReviews") or [])))

print("\n结果：%d 通过，%d 失败" % (_passed, _failed))
sys.exit(1 if _failed else 0)
