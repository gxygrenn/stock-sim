# -*- coding: utf-8 -*-
"""评审结论结构化契约 + 落库前确定性护栏（2026-12-08）。

背景：R3（note 可追溯）、R4（六项分量封闭清单）、R30（权重写基数）、R32（同日回买留证）
过去全靠评审自觉 + 收盘复盘抽查。现在写成纯函数校验 + HTTP 接线：
  · 执行类结论（buy/sell）缺必填字段 → 拒收，且**不写 reviewed 冷却**（否则票被打进
    60 分钟冷却，写不进去还评不了，是二次伤害）；
  · HOLD 类只记 warning，不阻断；
  · 结构化字段进队列条目 / reviewLog / signalLedger，执行端优先读 qtyMode。
"""
import json
import os
import sys
import threading
import urllib.request
from http.server import ThreadingHTTPServer

os.environ["NO_WORKER"] = "1"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server  # noqa: E402

R = server.sim_review

_p = _f = 0


def chk(name, cond, extra=""):
    global _p, _f
    if cond:
        _p += 1
        print("  PASS  %s" % name)
    else:
        _f += 1
        print("  FAIL  %s %s" % (name, extra))


CFG = {"reviewStrict": True, "ruleSetVersion": "R-set-v34"}
ITEM = {"code": "sh600000", "name": "测试股", "direction": "买入", "delta": 3.1}


def codes(res):
    return [v["code"] for v in res["violations"]]


print("一、八态 action 与三态桥接")
for a, t in (("buy", "buy"), ("add", "buy"), ("hold", "hold"), ("watch", "hold"),
             ("reduce", "sell"), ("sell", "sell"), ("avoid", "hold"), ("alert", "hold")):
    act, dt, bad = R.normalize_action(a, {"buy": "BUY", "sell": "SELL", "hold": "HOLD"}[t])
    chk("action=%s → decisionType=%s" % (a, t), act == a and dt == t and bad is None)
act, dt, bad = R.normalize_action("", "BUY")
chk("缺 action 时按 verdict 推导", act == "buy" and dt == "buy" and bad is None)
act, dt, bad = R.normalize_action("hold", "BUY")
chk("verdict 与 action 方向不一致 → 硬违规", bad is not None and bad["code"] == "action_verdict_mismatch")
act, dt, bad = R.normalize_action("梭哈", "BUY")
chk("清单外 action → 硬违规", bad is not None and bad["code"] == "bad_action")

print("二、买入侧必填：R1 封闭清单（R4）")
good_buy = {"code": "sh600000", "verdict": "BUY", "confidence": 70, "action": "buy",
            "note": "多头排列+相对强度高，量比 1.3。【R1命中:多头排列+相对强度高】",
            "metrics": {"delta": 3.1, "r1": ["多头排列", "相对强度高"], "r1Count": 2,
                        "volRatio": 1.3, "ret20": 8.0, "pct": 1.5}}
res = R.validate_review(good_buy, CFG, ITEM)
chk("合规买入零违规", res["ok"] and not codes(res), str(codes(res)))

res = R.validate_review({**good_buy, "note": "技术面尚可，但没给分量清单",
                         "metrics": {"delta": 3.1}}, CFG, ITEM)
chk("买入缺 r1（note 与字段都没有）→ 违规", "missing_r1_components" in codes(res), str(codes(res)))

res = R.validate_review({**good_buy, "note": "买压偏强。【R1命中:买压偏强】",
                         "metrics": {"delta": 3.1, "r1": ["买压偏强"]}}, CFG, ITEM)
chk("清单外分量（买压偏强）→ 硬违规",
    "r1_component_not_in_closed_list" in codes(res)
    and any(v["hard"] for v in res["violations"]), str(codes(res)))

res = R.validate_review({**good_buy, "metrics": {"delta": 3.1, "r1": ["多头排列"], "r1Count": 1}},
                        CFG, ITEM)
chk("只命中 1 项且无豁免 → buy_without_r1_support",
    "buy_without_r1_support" in codes(res), str(codes(res)))

res = R.validate_review({**good_buy, "metrics": {"delta": 3.1, "r1": ["多头排列"], "r1Count": 1},
                         "exempt": "R12豁免:逆势+2.1%"}, CFG, ITEM)
chk("带豁免标记 → 放行", res["ok"], str(codes(res)))

res = R.validate_review({**good_buy, "metrics": {"delta": 3.1, "r1": ["多头排列"], "r1Count": 3}},
                        CFG, ITEM)
chk("r1Count 与实际项数不符 → 违规", "r1_count_mismatch" in codes(res), str(codes(res)))

print("三、note 标记可解析成结构化字段（向后兼容）")
res = R.validate_review({"code": "sh600000", "verdict": "BUY", "confidence": 70,
                         "note": "【R1命中:多头排列+20日新高】delta 达标"},
                        CFG, ITEM)
chk("note 里的【R1命中:…】被解析为 r1",
    res["norm"]["metrics"]["r1"] == ["多头排列", "20日新高"], str(res["norm"]["metrics"]))
chk("delta 缺省时从队列条目补", res["norm"]["metrics"]["delta"] == 3.1)

print("四、卖出侧：R15 数量口径 + R23 减半")
sell_half = {"code": "sh600000", "verdict": "SELL", "confidence": 65, "action": "reduce",
             "qtyMode": "half", "note": "R23 提前减半。【R23减半:累-3.1%/日-1.2%/delta1.2/分量1】",
             "metrics": {"delta": 1.2}}
res = R.validate_review(sell_half, CFG, ITEM)
chk("结构化 qtyMode=half 合规", res["ok"], str(codes(res)))
chk("qtyMode=half 不算清仓腾位",
    server.sim_council._is_clear_sell({"review": {"verdict": "SELL", "note": "x",
                                                 "qtyMode": "half"}}) is False)
chk("结构化 qtyMode=clear 算清仓腾位",
    server.sim_council._is_clear_sell({"review": {"verdict": "SELL", "note": "x",
                                                 "qtyMode": "clear"}}) is True)
chk("旧 note 标记仍兜底生效",
    server.sim_council._is_clear_sell({"review": {"verdict": "SELL",
                                                 "note": "【R15清仓腾位:测试股 100股】"}}) is True)

res = R.validate_review({"code": "sh600000", "verdict": "SELL", "confidence": 65,
                         "note": "【R8处置:累-7%/分量1项/delta1.0】", "metrics": {"delta": 1.0}},
                        CFG, ITEM)
chk("卖出未给 qtyMode → 默认 partial 并记警告（不挡合规卖出）",
    res["ok"] and res["norm"]["qtyMode"] == "partial"
    and any(w["code"] == "qty_mode_defaulted_partial" for w in res["warnings"]),
    str(res["warnings"]))
res = R.validate_review({"code": "sh600000", "verdict": "SELL", "confidence": 65,
                         "note": "【R8处置:累-7%/分量1项/delta1.0】", "metrics": {"delta": 1.0}},
                        {**CFG, "reviewStrictQtyMode": True}, ITEM)
chk("打开 reviewStrictQtyMode 后缺 qtyMode → 违规",
    "missing_qty_mode" in codes(res), str(codes(res)))
res = R.validate_review({"code": "sh600000", "verdict": "SELL", "confidence": 65,
                         "note": "趋势破位，卖出。", "metrics": {"delta": 1.0}}, CFG, ITEM)
chk("卖出既无 R 标记也无 sellReason → 违规",
    "missing_sell_rule" in codes(res), str(codes(res)))

print("五、R30 权重基数 / R32 回买留证")
res = R.validate_review({**good_buy, "note": "买后总仓位 75%，按剩余额度裁剪。【R1命中:多头排列+相对强度高】"},
                        CFG, ITEM)
chk("note 有仓位百分比但无 weightBase → 默认只警告",
    res["ok"] and any(w["code"] == "missing_weight_base" for w in res["warnings"]),
    str(res["warnings"]))
res = R.validate_review({**good_buy, "note": "买后总仓位 75%。【R1命中:多头排列+相对强度高】"},
                        {**CFG, "reviewStrictWeightBase": True}, ITEM)
chk("打开 reviewStrictWeightBase 后 → 违规",
    "missing_weight_base" in codes(res), str(codes(res)))
res = R.validate_review({**good_buy, "note": "买后总仓位 75%。【R1命中:多头排列+相对强度高】",
                         "weightBase": "现金 31,100 + 持仓市值 68,900 ÷ 总资产 100,000"},
                        {**CFG, "reviewStrictWeightBase": True}, ITEM)
chk("给了 weightBase → 放行", res["ok"], str(codes(res)))

res = R.validate_review({**good_buy, "note": "同日止盈后回买。【R1命中:多头排列+相对强度高】"},
                        CFG, ITEM)
chk("回买缺卖价/现价 → 违规", "rebuy_missing_evidence" in codes(res), str(codes(res)))
res = R.validate_review({**good_buy, "note": "同日回买。【R1命中:多头排列+相对强度高】",
                         "rebuy": {"sellPrice": 152.25, "price": 155.65}}, CFG, ITEM)
chk("回买三数字齐备 → 放行并算出溢价",
    res["ok"] and abs(res["norm"]["rebuy"]["premiumPct"] - 2.233) < 0.01,
    str(res["norm"].get("rebuy")))
res = R.validate_review({**good_buy,
                         "note": "同日卖出价 152.25／现价 155.65／溢价 +2.23%，无放量，不回买。"
                                 "【R1命中:多头排列+相对强度高】"}, CFG, ITEM)
chk("note 里写了三数字 → 解析成结构化 rebuy（不因缺字段误拒）",
    res["ok"] and res["norm"]["rebuy"] is not None
    and abs(res["norm"]["rebuy"]["premiumPct"] - 2.233) < 0.01,
    str(res["norm"].get("rebuy")))

print("六、价格计划自洽（借鉴 DSA 护栏）")
res = R.validate_review({**good_buy, "pricePlan": {"entryLow": 10.0, "entryHigh": 9.0}}, CFG, ITEM)
chk("entryLow > entryHigh → 硬违规", "entry_range_invalid" in codes(res), str(codes(res)))
res = R.validate_review({**good_buy, "pricePlan": {"entryLow": 10.0, "entryHigh": 10.5,
                                                  "stopLoss": 11.0, "targetPrice": 12.0}}, CFG, ITEM)
chk("止损高于入场上沿 → 硬违规", "stop_loss_not_below_entry_high" in codes(res), str(codes(res)))
res = R.validate_review({**good_buy, "pricePlan": {"entryLow": 10.0, "stopLoss": 11.0}}, CFG, ITEM)
chk("只给 entryLow 时止损高于入场 → 硬违规",
    "stop_loss_not_below_entry_high" in codes(res), str(codes(res)))

print("七、拒收口径：执行类拒、HOLD 只警告、开关可回退")
bad_buy = R.validate_review({**good_buy, "note": "技术面尚可，但没给分量清单",
                              "metrics": {"delta": 3.1}}, CFG, ITEM)
chk("严格模式 + 执行类违规 → 拒收", R.should_reject(bad_buy, CFG) is True, str(codes(bad_buy)))
bad_hold = R.validate_review({"code": "sh600000", "verdict": "HOLD", "confidence": 60,
                              "note": "总仓位 81% 已满，观望"}, CFG, ITEM)
chk("HOLD 的同类问题降级为 warning，不拒收",
    R.should_reject(bad_hold, CFG) is False and bad_hold["warnings"], str(bad_hold))
chk("reviewStrict=false → 一律不拒收", R.should_reject(bad_buy, {"reviewStrict": False}) is False)
hard = R.validate_review({**good_buy, "confidence": 500}, CFG, ITEM)
chk("硬违规（confidence 越界）在 HOLD 上也拒收",
    R.should_reject(hard, CFG) is True)

print("八、HTTP 接线：拒收不写冷却，合规写结构化字段与台账")
server.in_trading_hours = lambda now=None: False
server.set_account("cn_conservative")
s = server.default_state("cn_conservative")
s["priceMode"] = "test"
s["cash"] = 100000.0
s["holdings"] = []
s["pool"] = [{"name": "测试股", "code": "sh600000", "tags": "半导体"}]
s["poolQuote"] = {"sh600000": {"price": 10.0}}
cid = "1" * 32
s["pendingReview"] = [dict(ITEM, state="waiting", queuedAt=server.now_str(),
                           px=10.0, time=server.now_str(), candidateId=cid)]
server._states["cn_conservative"] = s
server.save_state()

srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()


def post(path, payload):
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path),
                                 data=json.dumps(payload).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return dict(json.loads(e.read().decode("utf-8")), httpStatus=e.code)


try:
    resp = post("/api/review_done?account=cn_conservative",
                {"code": "sh600000", "verdict": "BUY", "confidence": 70,
                 "note": "无分量清单", "metrics": {"delta": 3.1}, "candidateId": cid})
    chk("违规买入被拒收", resp.get("ok") is False and resp.get("rejected") is True, str(resp)[:120])
    chk("拒收带违规码", any(v["code"] == "missing_r1_components"
                            for v in (resp.get("violations") or [])), str(resp)[:160])
    st = server._states["cn_conservative"]
    chk("拒收不写 reviewed 冷却", "sh600000" not in (st.get("reviewed") or {}),
        str(st.get("reviewed")))
    chk("拒收不动队列", len(st["pendingReview"]) == 1)
    chk("拒收不写台账", not (st.get("signalLedger") or []))

    route = "/api/review_done?account=cn_conservative"
    missing_id = post(route, good_buy)
    chk("缺候选 ID 拒绝，不按代码找当前候选", missing_id.get("httpStatus") == 400)
    buy_payload = dict(good_buy, candidateId=cid)
    resp = post(route, buy_payload)
    chk("合规买入写回成功", resp.get("ok") is True and resp.get("action") == "buy", str(resp)[:120])
    st = server._states["cn_conservative"]
    it = st["pendingReview"][0]
    approved = dict(it)
    chk("队列条目带结构化 review",
        (it.get("review") or {}).get("ruleSet") == "R-set-v34"
        and (it.get("review") or {}).get("decisionType") == "buy", str(it.get("review"))[:160])
    chk("reviewLog 带 ruleSet/action",
        (st["reviewLog"][-1].get("ruleSet") == "R-set-v34"
         and st["reviewLog"][-1].get("action") == "buy"), str(st["reviewLog"][-1])[:160])
    chk("信号台账落一条", len(st.get("signalLedger") or []) == 1)
    chk("台账记了评审时价格",
        abs((st["signalLedger"][0].get("priceAtReview") or 0) - 10.0) < 0.01,
        str(st["signalLedger"][0].get("priceAtReview")))

    again = post(route, buy_payload)
    chk("相同请求重试只确认、不重复写入", again.get("duplicate") and len(st["reviewLog"]) == 1
        and len(st["signalLedger"]) == 1)
    changed = post(route, dict(buy_payload, confidence=75))
    chk("同一候选不同请求不可覆盖", changed.get("error") == "candidate_already_reviewed")
    old_cid = "2" * 32
    hold_cid = "3" * 32
    st["pendingReview"] = [dict(ITEM, state="waiting", queuedAt="2000-01-01 09:00:00",
                                candidateId=old_cid, px=10.0)]
    old = post(route, dict(buy_payload, candidateId=old_cid))
    chk("候选尚未清理也拒绝过期提交", old.get("error") == "candidate_missing_or_expired")
    st["pendingReview"] = [dict(ITEM, state="waiting", queuedAt=server.now_str(),
                                candidateId=hold_cid, px=10.0)]
    old = post(route, dict(buy_payload, candidateId=old_cid))
    chk("过期请求不会命中新入队的同一股票", old.get("httpStatus") == 409
        and st["pendingReview"][0]["candidateId"] == hold_cid
        and len(st["reviewLog"]) == 1)
    resp = post(route, {"code": "sh600000", "verdict": "HOLD", "confidence": 55,
                       "candidateId": hold_cid, "note": "总仓位 81% 已满，观望【R1达标但服从仓位否决】"})
    chk("HOLD 写回成功且出队", resp.get("ok") is True and not server._states["cn_conservative"]["pendingReview"])
    led = server._states["cn_conservative"]["signalLedger"]
    chk("HOLD 也落台账（误杀归因的原料）", len(led) == 2 and led[-1]["action"] == "hold",
        str(led[-1])[:120])

    again = post(route, buy_payload)
    chk("出队后可确认旧请求，但不会重新批准", again.get("duplicate") and not again.get("queued")
        and len(st["reviewLog"]) == 2)
    with urllib.request.urlopen(
            "http://127.0.0.1:%d/api/review_receipt?account=cn_conservative&candidateId=%s" % (port, cid),
            timeout=30) as r:
        receipt = json.loads(r.read().decode("utf-8"))["review"]
    chk("只读回执精确关联批准记录", receipt["requestHash"] == st["reviewLog"][0]["requestHash"])
    st["pendingReview"] = [approved]
    from unittest.mock import patch
    with (patch.object(server, "in_trading_hours", return_value=True),
          patch.object(server, "approved_age_hours", return_value=0),
          patch.object(server, "current_price", return_value=10.1),
          patch.object(server.sim_web, "maybe_catchup", side_effect=AssertionError("read only"))):
        with urllib.request.urlopen(
                "http://127.0.0.1:%d/api/state?account=cn_conservative&readOnly=1" % port, timeout=30) as r:
            view = json.loads(r.read().decode("utf-8"))
        chk("只读状态不会触发补单", not view["trades"] and view["pendingReview"][0]["candidateId"] == cid)
        chk("模拟撮合按批准候选执行一次", server.execute_approved(st) == 1)
    chk("同股票最新 HOLD 不能抢走成交回填", st["reviewLog"][0]["fillPrice"] == 10.1
        and st["reviewLog"][1]["fillPrice"] is None and st["trades"][0]["candidateId"] == cid)

    with urllib.request.urlopen(
            "http://127.0.0.1:%d/api/review_stats?account=cn_conservative" % port, timeout=30) as r:
        stats = json.loads(r.read().decode("utf-8"))
    chk("GET /api/review_stats 可用", stats.get("engineVersion") == R.SIGNAL_ENGINE_VERSION,
        str(stats)[:120])
finally:
    srv.shutdown()
    srv.server_close()

print("\n结果：PASS %d / FAIL %d" % (_p, _f))
sys.exit(1 if _f else 0)
