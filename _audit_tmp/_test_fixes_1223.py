# -*- coding: utf-8 -*-
"""2026-12-23 四项复盘问题修复的离线单元测试（不访问网络、不写线上状态）。"""
import datetime
import json
import os
import sys
import tempfile

ROOT = r"C:\Users\49928\WorkBuddy\2026-09-30-19-04-40"
sys.path.insert(0, ROOT)
import _intraday as M

# 隔离真实 _r39_protect.json：测试期间指向临时文件
_tmpdir = tempfile.mkdtemp(prefix="r39test_")
M.R39_PROTECT_FILE = os.path.join(_tmpdir, "_r39_protect.json")
M._PEND_REAL = M.PENDING_FILE if hasattr(M, "PENDING_FILE") else None
import _risk as RISK

today = datetime.date.today()


def mk_trade(code, side, price, dt, pnl=None, reason=""):
    d = {"code": code, "side": side, "price": price, "time": dt.strftime("%Y-%m-%d %H:%M:%S"),
         "reason": reason, "qty": 100}
    if pnl is not None:
        d["pnl"] = pnl
        d["pnlPct"] = -5.0 if pnl < 0 else 2.0
    return d


# 构造 20 个连续工作日日期供 n_td 计算
dates = []
d = today
while len(dates) < 30:
    if d.weekday() < 5:
        dates.append(d.strftime("%Y-%m-%d"))
    d -= datetime.timedelta(days=1)
dates.sort()
M._bar_dates = lambda code: dates  # 全部代码共用测试交易日历

def dt_at_offset(n_td_ago):
    return datetime.datetime.strptime(dates[-1 - n_td_ago], "%Y-%m-%d").replace(hour=10, minute=0)

# 确保 cur_sess 与 _bar_dates 最新日期对齐：美股用真实当前美东日期
et_today = M._et_now().strftime("%Y-%m-%d")
# 若今天美东日期不在测试 dates 末尾，用动态生成：改为按 dates 构造后，让 _to_session_date 对齐
# 简化：卖出时间直接用相对于今天的日期，同时保证 dates 覆盖对应范围
failures = []

def check(name, cond, detail=""):
    if cond:
        print("PASS", name)
    else:
        print("FAIL", name, detail)
        failures.append(name)


# ---------- 1. R20 / R25 / R32 ----------
code = "usTME"
# 2 个自然日前卖出（跨至少 1 个交易日）
t_sell = (datetime.datetime.now() - datetime.timedelta(days=2)).replace(hour=10, minute=0)
sell_d = t_sell.strftime("%Y-%m-%d")
dates2 = sorted(set(dates + [sell_d]))
M._bar_dates = lambda c: dates2
s1 = {"trades": [mk_trade(code, "卖出", 10.18, t_sell, pnl=-20)], "config": {}}
prem_expected = (10.42 / 10.18 - 1) * 100
rb = M._rebuy_info(code, s1, 10.42)
check("R20 计算回补溢价", rb["r20"] is not None and abs(rb["r20"][0] - prem_expected) < 1e-6, str(rb))

# 预检应包含 R20
p_item = {"code": code, "name": "腾讯音乐", "direction": "买入", "delta": 2.9, "reason": "综合信号"}
tech = {"ret20": 5.0, "pct": 1.0, "volRatio": 1.0, "comps": ["多头排列", "相对强度高"], "last": 10.42, "atrPct": 2.0}
s_full = {"trades": s1["trades"], "config": {"stopLossPct": -6, "takeProfitPct": 8, "trailPct": 5}}
_, trig = M._precheck(p_item, s_full, None, tech, {}, cb={"recommendation": "TRADING_ALLOWED"})
check("预检触发 R20", "R20" in trig, str(trig))

cap_ok = {"ok": True, "cap": 5000, "minBuy": 2000, "nHold": 1, "maxHold": 10}
# 硬闸门：无豁免应拦截
blocks = M._buy_gate({"code": code, "verdict": "BUY", "action": "buy", "note": "普通买入"},
                     s_full, p_item, tech, cap_ok, {"recommendation": "TRADING_ALLOWED"}, {}, 100000)
check("硬闸门拦截 R20 无豁免", any(r == "R20" for r, _ in blocks), str(blocks))

# 有豁免但量比不足 1.2 → 仍拦截
blocks_vr_low = M._buy_gate({"code": code, "verdict": "BUY", "action": "buy", "note": "【R20豁免:催化】"},
                           s_full, p_item, tech, cap_ok, {"recommendation": "TRADING_ALLOWED"}, {}, 100000)
check("R20豁免量比不足仍拦截", any(r == "R20" for r, _ in blocks_vr_low))

# 有豁免且量比≥1.2 且溢价≤5% → 放行 R20
tech_good = dict(tech, volRatio=1.4)
blocks_ex = M._buy_gate({"code": code, "verdict": "BUY", "action": "buy", "note": "行业供给催化【R20豁免:催化+量比1.4】"},
                        s_full, p_item, tech_good, cap_ok, {"recommendation": "TRADING_ALLOWED"}, {}, 100000)
check("R20有效豁免放行", not any(r == "R20" for r, _ in blocks_ex), str(blocks_ex))

# 溢价>5% 即使有 R20豁免也拦截
blocks_over5 = M._buy_gate({"code": code, "verdict": "BUY", "action": "buy", "note": "【R20豁免:催化+量比2.0】"},
                           s_full, p_item, dict(tech, last=10.9, volRatio=2.0), cap_ok, {"recommendation": "TRADING_ALLOWED"}, {}, 100000)
check("R20溢价>5%绝对拦截", any(r == "R20" for r, _ in blocks_over5), str(blocks_over5))

# R25：构造 8 个交易日前止损卖出，溢价 12%
sell_dt25 = dt_at_offset(9)
# 确保 sell_dt25 距离当前美东日期 6~20 个交易日
s25_dates = sorted(set(dates2 + [sell_dt25.strftime("%Y-%m-%d")]))
M._bar_dates = lambda c: s25_dates
s25 = {"trades": [mk_trade(code, "卖出", 100.0, sell_dt25, pnl=-500, reason="止损")], "config": {}}
rb25 = M._rebuy_info(code, s25, 112.0)
if rb25["r25"] is not None:
    b25 = M._buy_gate({"code": code, "verdict": "BUY", "action": "buy", "note": "趋势强"},
                      s25, p_item, dict(tech, last=112.0, volRatio=1.2), cap_ok, {"recommendation": "TRADING_ALLOWED"}, {}, 100000)
    check("R25止损回补≥10%拦截", any(r == "R25" for r, _ in b25), str(b25))
else:
    check("R25窗口计算", False, "r25 未命中 ntd=" + str(rb25))

# ---------- 2. R39 强候选 TTL 保护 ----------
# 模拟 review() 离线环境
pend_rows = [
    {"code": "sz00001", "name": "强候选A", "direction": "买入", "delta": 6.0, "state": "waiting", "candidateId": "a" * 32, "queuedAt": "2026-12-23 14:00:00"},
    {"code": "sz00002", "name": "非仅熔断B", "direction": "买入", "delta": 5.5, "state": "waiting", "candidateId": "b" * 32, "queuedAt": "2026-12-23 14:00:00"},
    {"code": "sz00003", "name": "弱候选C", "direction": "买入", "delta": 2.2, "state": "waiting", "candidateId": "c" * 32, "queuedAt": "2026-12-23 14:00:00"},
]
fake_cb = {"recommendation": "COOLDOWN", "triggered_rules": [
    {"rule": "losing_streak_cooldown", "active_until": (datetime.datetime.now() + datetime.timedelta(hours=20)).strftime("%Y-%m-%dT%H:%M:%S")}]}
fake_state = {
    "cash": 50000, "config": {"buyPct": 35, "minBuyAmount": 2000, "maxTotalPos": 80, "stopLossPct": -8, "takeProfitPct": 20, "trailPct": 5},
    "holdings": [], "pendingReview": pend_rows, "trades": [mk_trade("sz00003", "卖出", 10, t_sell, pnl=-300)],
}
# 让 fake_cb 不被真实连亏覆盖（fake_state 只有 1 笔亏损可能不触发真实熔断）
_orig_cb = RISK.circuit_breaker
RISK.circuit_breaker = lambda s, *a, **kw: fake_cb
M._cur_px = lambda c, t, hm=None: (t or {}).get("last") or 10.0

def fake_tech(code):
    if code == "sz00002":
        return {"ret20": 40.0, "pct": 1.0, "volRatio": 1.0, "comps": ["多头排列"] * 4, "last": 10.0, "atrPct": 2.0}  # 额外触发 R41(>35%)，不应被保护
    return {"ret20": 5.0, "pct": 1.0, "volRatio": 1.2, "comps": ["多头排列"] * 4, "last": 10.0, "atrPct": 2.0}

M._tech = fake_tech
M._quote_cache = {}
sent_posts = []
def fake_call(path, payload=None, timeout=120):
    if path.startswith("/api/version"):
        return 200, {"features": ["reviewCandidateId"]}
    if path.startswith("/api/state"):
        return 200, fake_state
    if path.startswith("/api/review_done"):
        sent_posts.append((path, payload))
        # 模拟服务端把写回的票移出 waiting
        for p in list(fake_state["pendingReview"]):
            if p["candidateId"] == payload.get("candidateId"):
                fake_state["pendingReview"].remove(p)
        return 200, {"ok": True, "candidateId": payload.get("candidateId"), "verdict": payload.get("verdict")}
    return 200, {}
M.call = fake_call
# 让 validate_review 不拦测试项（本地模拟校验通过）
sys.path.insert(0, os.path.join(ROOT, "multi-market"))
import server as SRV
_orig_vr = SRV.sim_review.validate_review
SRV.sim_review.validate_review = lambda it, cfg=None, p=None: {"violations": [], "warnings": []}

# 重定向 review 的 PENDING_FILE 到临时目录
M.PENDING_FILE = os.path.join(_tmpdir, "_review_pending.json") if hasattr(M, "PENDING_FILE") else M.PENDING_FILE
import inspect
src_ok = True
rev_items = [
    {"account": "cn_aggressive", "code": "sz00001", "candidateId": "a" * 32, "verdict": "HOLD", "action": "hold", "confidence": 80, "ruleSet": "R-set-v33", "metrics": {"delta": 6.0}, "note": "R39熔断禁买：账户熔断期禁新仓【R39熔断禁买】"},
    {"account": "cn_aggressive", "code": "sz00002", "candidateId": "b" * 32, "verdict": "HOLD", "action": "hold", "confidence": 80, "ruleSet": "R-set-v33", "metrics": {"delta": 5.5}, "note": "R39熔断 + R41 20日涨幅40%超标"},
    {"account": "cn_aggressive", "code": "sz00003", "candidateId": "c" * 32, "verdict": "HOLD", "action": "hold", "confidence": 80, "ruleSet": "R-set-v33", "metrics": {"delta": 2.2}, "note": "R39熔断禁买"},
]
tmp_rev = os.path.join(_tmpdir, "rev.json")
json.dump(rev_items, open(tmp_rev, "w", encoding="utf-8"), ensure_ascii=False)
# 规避 _file_lock 真路径干扰：把 locked 换成空上下文
import contextlib
M.locked = lambda *a, **k: contextlib.nullcontext()
M._readback = lambda *a: {"landed": False, "why": "test"}
M._log_submitted = lambda rec: None
M._hb = lambda *a, **k: None
rc = M.review(tmp_rev)
check("R39 保护留存 sz00001 不出队", any(p["code"] == "sz00001" for p in fake_state["pendingReview"]), str([p["code"] for p in fake_state["pendingReview"]]))
check("同时触发 R41 的强候选不保护、正常出队", not any(p["code"] == "sz00002" for p in fake_state["pendingReview"]))
check("非强候选（δ2.2）不保护、正常出队", not any(p["code"] == "sz00003" for p in fake_state["pendingReview"]))
check("保护项 POST 次数正确（仅 2 条被发出）", len(sent_posts) == 2, str(len(sent_posts)))
check("review() 保护留存返回码为 0", rc == 0, str(rc))
SRV.sim_review.validate_review = _orig_vr
RISK.circuit_breaker = _orig_cb

# ---------- 3. settle_check 幂等与窗口 ----------
settle_posts = []
now_hm = datetime.datetime.now().hour * 60 + datetime.datetime.now().minute
# 根据当前时间构造 mock state：让测试始终有确定性预期
from sim_account import _closed_session_label
exp_cn = _closed_session_label("cn")

def run_settle_case(hist_last):
    st_data = {"history": [{"date": hist_last, "total": 100000.0}], "cash": 50000.0, "holdings": []}
    def c2(path, payload=None, timeout=120):
        if path.startswith("/api/settle"):
            settle_posts.append(path)
            st_data["history"].append({"date": exp_cn, "total": 100010.0})
            return 200, {"ok": True}
        if path.startswith("/api/state"):
            return 200, st_data
        return 200, {}
    old_call = M.call
    M.call = c2
    try:
        r = M.settle_check(["cn_conservative"])
    finally:
        M.call = old_call
    return r

settle_posts.clear()
run_settle_case(exp_cn)  # 已最新 → 不应 POST
check("settle 已最新零写入", len(settle_posts) == 0, str(settle_posts))
settle_posts.clear()
prev_day = (datetime.datetime.now() - datetime.timedelta(days=1)).strftime("%Y-%m-%d")
r_sc = run_settle_case(prev_day)
if now_hm >= 15 * 60 + 10 and datetime.datetime.now().weekday() < 5:
    check("settle 窗口内缺失则触发并补入", r_sc == 0 and len(settle_posts) == 1, str(settle_posts))
else:
    check("settle 非窗口不强写", r_sc == 0 and len(settle_posts) == 0, str(settle_posts))

# ---------- 4. _self_check 日期口径 ----------
import _self_check as SC
now_test = datetime.datetime(2026, 12, 23, 17, 20)
exp_us, ok_us = SC.expected_hist_labels("us", now_test)
check("us 12-23 17:20 期望标签为 12-22", exp_us == "2026-12-22" and "2026-12-22" in ok_us, str((exp_us, ok_us)))
exp_cn_s, ok_cn_s = SC.expected_hist_labels("cn_conservative", now_test)
check("cn 12-23 17:20 期望标签为 12-23", exp_cn_s == "2026-12-23", str(exp_cn_s))

print("\nTOTAL FAILURES:", len(failures), failures)
sys.exit(1 if failures else 0)
