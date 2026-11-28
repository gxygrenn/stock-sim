# -*- coding: utf-8 -*-
"""R21 按剩余额度裁剪买入 + R23 减半卖出（2026-11-28，用户拍板「全都调整」）。

两案：
1. 总仓位自锁：us 11-28 仓位 68.9%、现金 31.1%，一笔按现金两成的单买完必然
   75% > 70% 防守档，六条 δ2.3~2.9 候选被同一个理由全否、零成交。
   改为执行端按「总仓位剩余额度」裁剪预算：能买就买小一点；剩余额度低于最小
   下单额才弃单。档位口径按 config：防守档 regimePosCap，其余档 maxTotalPos。
2. R23 减半被当成清仓：cnc 迈瑞 81 股 note 写「先减半仓观察」，但它是 forced
   强制复核项，执行端按 R15 卖全量，卖后 +2.77%（少赚约 397 元）。
   改为 note 带【R23减半】的 SELL 卖一半（向下取整、至少 1 股），不算腾位。
"""
import os, sys
os.environ["NO_WORKER"] = "1"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server

server.in_trading_hours = lambda *a, **k: True


def _stub_cp(s, item):
    """poolQuote 优先、持仓价兜底（沿用 _test_swap_gate 的打桩法）。"""
    code = item.get("code") if isinstance(item, dict) else item
    pq = (s.get("poolQuote") or {}).get(code) or {}
    if (pq.get("price") or 0) > 0:
        return pq["price"]
    for h in s.get("holdings") or []:
        if h.get("code") == code and (h.get("price") or 0) > 0:
            return h["price"]
    return 0.0


server.current_price = _stub_cp

_passed = 0
_failed = 0


def chk(name, cond, extra=""):
    global _passed, _failed
    if cond:
        _passed += 1
        print("  PASS  %s %s" % (name, extra))
    else:
        _failed += 1
        print("  FAIL  %s %s" % (name, extra))


def mk_state(tier="neutral", cash=31100.0, mv_total=68900.0, min_buy=1000.0):
    """cnc：持仓市值 68,900 + 现金 31,100 = 总资产 100,000（仓位 68.9%）。"""
    server.set_account("cn_conservative")
    s = server.default_state("cn_conservative")
    c = s["config"]
    c["maxPosPct"] = 30
    c["maxTotalPos"] = 92
    c["regimePosCap"] = 70
    c["minBuyAmount"] = min_buy
    c["buyPct"] = 20
    c["maxHold"] = 8
    c["sameDayBuyMax"] = 1
    c["trimPct"] = 99
    s["priceMode"] = "test"
    s["regime"] = {"enabled": True, "tier": tier}
    s["trades"] = []
    s["reviewed"] = {}
    s["holdings"] = [{"name": "旧仓A", "code": "sh600001", "shares": 1000,
                      "price": 48.9, "cost": 50.0, "pct": 0.0},
                     {"name": "旧仓B", "code": "sh600002", "shares": 1000,
                      "price": 20.0, "cost": 20.0, "pct": 0.0}]
    s["cash"] = cash
    s["pool"] = [{"name": "旧仓A", "code": "sh600001"},
                 {"name": "旧仓B", "code": "sh600002"},
                 {"name": "新候选", "code": "sh600009"}]
    s["poolQuote"] = {"sh600009": {"price": 100.0, "pct": 1.0}}
    s["pendingReview"] = [{
        "code": "sh600009", "name": "新候选", "direction": "买入", "state": "approved",
        "queuedAt": server.now_str(), "reviewedAt": server.now_str(),
        "review": {"verdict": "BUY", "confidence": 72, "note": "R1命中:多头排列+20日新高【R1命中】"},
    }]
    return s


print("一、中性档：上限按 maxTotalPos（92%），不再被 70% 卡死")
s = mk_state(tier="neutral", min_buy=2000.0)
qty_done = server.execute_approved(s)
tr = [t for t in s["trades"] if t["side"] == "买入"]
chk("中性档买入成交", qty_done == 1 and len(tr) == 1)
chk("成交额≈现金两成 6,220（非按 70% 弃单）",
    tr and abs(tr[0]["price"] * tr[0]["qty"] - 6200.0) <= 100.0,
    "→ %s" % (tr[0]["qty"] if tr else None))

print("二、防守档：按剩余额度裁剪，买小一点而不是弃单")
s = mk_state(tier="defense", min_buy=1000.0)   # 上限 70% → 剩余 1,100
qty_done = server.execute_approved(s)
tr = [t for t in s["trades"] if t["side"] == "买入"]
chk("防守档仍成交（裁剪）", qty_done == 1 and len(tr) == 1)
chk("成交股数=剩余额度 1,100/100 → 11 股", tr and tr[0]["qty"] == 11,
    "→ %s" % (tr[0]["qty"] if tr else None))
pos_after = sum(h["price"] * h["shares"] for h in s["holdings"] if h["shares"] > 0)
total_after = s["cash"] + pos_after
chk("买后仓位 %.3f%% ≤ 70.01%%（含买入手续费）" % (pos_after / total_after * 100),
    pos_after / total_after * 100 <= 70.01)

print("三、防守档剩余额度低于最小下单 → 弃单并写明原因")
s = mk_state(tier="defense", min_buy=2000.0)   # 剩余 1,100 < 2,000
qty_done = server.execute_approved(s)
exp = s.get("expiredReviews") or []
chk("未成交", qty_done == 0 and not s["trades"])
chk("出队原因为总仓位剩余额度不足", exp and "总仓位剩余额度" in exp[-1]["why"],
    "→ %s" % (exp[-1]["why"] if exp else "无"))


def mk_sell_state(note, forced=True, shares=81, price=177.1):
    server.set_account("cn_conservative")
    s = server.default_state("cn_conservative")
    s["priceMode"] = "test"
    s["config"]["sameDayBuyMax"] = 1
    s["holdings"] = [{"name": "迈瑞医疗", "code": "sz300760", "shares": shares,
                      "price": price, "cost": 182.2, "pct": 0.0}]
    s["cash"] = 90000.0
    s["pool"] = [{"name": "迈瑞医疗", "code": "sz300760"}]
    s["poolQuote"] = {"sz300760": {"price": price}}
    s["pendingReview"] = [{
        "code": "sz300760", "name": "迈瑞医疗", "direction": "卖出", "state": "approved",
        "forced": forced, "queuedAt": server.now_str(), "reviewedAt": server.now_str(),
        "review": {"verdict": "SELL", "confidence": 70, "note": note},
    }]
    return s


R23_NOTE = "R23提前减半：累-2.79%技术面转弱，先减半仓观察。【R23减半:累-2.79%/日-1.77%/delta-1.2/分量1】"

print("四、R23 减半：forced 也卖一半（81 股 → 40 股，余 41）")
s = mk_sell_state(R23_NOTE)
server.execute_approved(s)
tr = [t for t in s["trades"] if t["side"] == "卖出"]
chk("成交 40 股", tr and tr[0]["qty"] == 40, "→ %s" % (tr[0]["qty"] if tr else None))
chk("持仓余 41 股", s["holdings"][0]["shares"] == 41, "→ %s" % s["holdings"][0]["shares"])

print("五、forced 无 R23 标记：仍按 R15 清仓（旧行为不变）")
s = mk_sell_state("浮亏-6.2%触及强制复核线，破位止损。【R8处置:累-6.2% 分量1 delta-1.0】")
server.execute_approved(s)
tr = [t for t in s["trades"] if t["side"] == "卖出"]
chk("成交 81 股（清仓）", tr and tr[0]["qty"] == 81, "→ %s" % (tr[0]["qty"] if tr else None))

print("六、清仓口径：R23 标记不算腾位，forced 无标记算清仓")
chk("R23 标记 → 非清仓",
    server._is_clear_sell({"forced": True, "review": {"verdict": "SELL", "note": R23_NOTE}}) is False)
chk("forced 无标记 → 清仓",
    server._is_clear_sell({"forced": True, "review": {"verdict": "SELL", "note": "止损"}}) is True)

print("\n结果：%d 通过，%d 失败" % (_passed, _failed))
sys.exit(1 if _failed else 0)
