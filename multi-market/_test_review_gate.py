# -*- coding: utf-8 -*-
"""确定性硬闸门 + 待写回标记/回读测试（_intraday._buy_gate / review()，2026-12-20）。"""
import contextlib
import datetime
import io
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "multi-market"))
os.environ["NO_WORKER"] = "1"
import _intraday as I
import _audit_chain as C
import server  # noqa: E402,F401

_p = _f = 0


def chk(name, cond, extra=""):
    global _p, _f
    if cond:
        _p += 1
        print("  PASS  %s" % name)
    else:
        _f += 1
        print("  FAIL  %s %s" % (name, extra))


CFG = {"buyPct": 20, "minBuyAmount": 300, "maxTotalPos": 92, "maxHold": 8,
       "headroomBuffer": 0.8, "sameDayBuyMax": 2, "stopLossPct": -6}
ST = {"account": "us", "cash": 100000.0, "holdings": [], "trades": [], "config": CFG}
CAP = {"ok": True, "cap": 20000.0, "minBuy": 300, "maxHold": 8, "nHold": 0, "bought": 0,
       "sameDayBuyMax": 2}
TECH = {"ret20": 8.0, "pct": 1.0, "volRatio": 1.5, "comps": ["多头排列", "相对强度高"],
        "last": 100.0, "stale": False, "atrPct": 2.0, "base": "2026-11-24"}
ITEM = {"code": "usAAPL", "verdict": "BUY", "action": "buy", "metrics": {"delta": 3.0}}
PEND = {"code": "usAAPL", "delta": 3.0, "reason": "综合信号: 多头排列+1 相对强度高+1"}


def gate(**kw):
    a = dict(it=ITEM, s=ST, pend_item=PEND, tech=TECH, cap=CAP, cb=None, hold_map={}, total=100000)
    a.update(kw)
    return [r for r, _ in I._buy_gate(a["it"], a["s"], a["pend_item"], a["tech"], a["cap"],
                                      a["cb"], a["hold_map"], a["total"])]


chk("正常 BUY 放行", gate() == [])
chk("非 BUY 不拦", gate(it={"code": "usAAPL", "verdict": "HOLD"}, pend_item={}) == [])
chk("R39 熔断未到期 → 拦", "R39" in gate(cb={"recommendation": "HALTED", "triggered_rules": []}))
chk("R39 熔断已过期 → 不拦", "R39" not in gate(cb={
    "recommendation": "COOLDOWN",
    "triggered_rules": [{"active_until": "2026-12-17T14:30:00"}]}))
h_below = {"usaapl": {"code": "usAAPL", "price": 9.0, "cost": 10.0, "shares": 10}}
h_above = {"usaapl": {"code": "usAAPL", "price": 11.0, "cost": 10.0, "shares": 10}}
chk("R35 现价<均价 → 拦", "R35" in gate(hold_map=h_below))
chk("R35 现价>均价 → 不拦", "R35" not in gate(hold_map=h_above))
chk("R41 20日>35% → 拦", "R41" in gate(tech=dict(TECH, ret20=38.0)))
chk("R24 20日≥25%+无动能 → 拦", "R24" in gate(tech=dict(TECH, ret20=26.0, pct=1.0, volRatio=1.5)))
chk("R24 当日+3% 量比1.3 双确认 → 不拦",
    "R24" not in gate(tech=dict(TECH, ret20=26.0, pct=3.0, volRatio=1.3)))
chk("R24 当日+6% 不算双确认 → 拦", "R24" in gate(tech=dict(TECH, ret20=26.0, pct=6.0, volRatio=1.6)))
chk("R19 当日-8% → 拦", "R19" in gate(tech=dict(TECH, pct=-8.0)))
chk("R19 缩量-4% delta2.2 → 拦", "R19" in gate(tech=dict(TECH, pct=-4.0, volRatio=0.5),
                                              pend_item=dict(PEND, delta=2.2)))
chk("R19 缩量-4% delta3.2 → 不拦", "R19" not in gate(tech=dict(TECH, pct=-4.0, volRatio=0.5),
                                                 pend_item=dict(PEND, delta=3.2)))
chk("R19 放量-4% → 不拦", "R19" not in gate(tech=dict(TECH, pct=-4.0, volRatio=1.1)))
chk("R19 分量≥4 豁免", "R19" not in gate(tech=dict(TECH, pct=-4.0, volRatio=0.5,
                                                 comps=["多头排列", "相对强度高", "20日新高", "阳线突破"]),
                                        pend_item=dict(PEND, delta=2.2)))
chk("R38 快讯买入分量不足 → 拦", "R38" in gate(pend_item=dict(PEND, reason="快讯:利好", delta=3.0),
                                           tech=dict(TECH, comps=["多头排列"])))
chk("R38 快讯买入分量3 δ3.1 → 不拦",
    "R38" not in gate(pend_item=dict(PEND, reason="快讯:利好", delta=3.1),
                      tech=dict(TECH, comps=["多头排列", "相对强度高", "20日新高"])))
chk("stale 日K → R44 数据降级禁买（fail-closed）",
    gate(tech=dict(TECH, stale=True, ret20=30.0, pct=-9.0)) == ["R44"])
chk("无 tech（取数失败）→ R44", gate(tech=None) == ["R44"])
chk("缺 atrPct → R44", "R44" in gate(tech=dict(TECH, atrPct=None)))
chk("ATR14% 5.8 > 5 → R45", "R45" in gate(tech=dict(TECH, atrPct=5.8)))
chk("ATR14% 4.9 不触发 R45", "R45" not in gate(tech=dict(TECH, atrPct=4.9)))
chk("预算不足 → R21", "R21" in gate(cap=dict(CAP, ok=False, cap=100.0)))
chk("当日限买用尽 → sameDayBuyMax", "sameDayBuyMax" in gate(cap=dict(CAP, bought=2)))
chk("满席不拦（swapGate 先卖后买）", gate(cap=dict(CAP, nHold=8, maxHold=8)) == [])

# ---- review() 端到端：R41 拦截不发请求；超时回读已落库不重发 ----
tmp = tempfile.mkdtemp()
I.PENDING_FILE = os.path.join(tmp, "pending.json")
I.SUBMIT_LOG = os.path.join(tmp, "submitted.jsonl")
I.HB_FILE = os.path.join(tmp, "heartbeat.json")

now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
state = {"account": "us", "cash": 100000.0, "holdings": [], "trades": [],
         "reviewLog": [], "config": CFG,
         "pendingReview": [
             {"code": "usAAPL", "name": "苹果", "direction": "买入", "delta": 3.0,
              "reason": "综合信号: 多头排列+1 相对强度高+1", "state": "waiting"},
             {"code": "usMSFT", "name": "微软", "direction": "买入", "delta": 3.0,
              "reason": "综合信号: 多头排列+1 相对强度高+1", "state": "waiting"}]}
calls = []
receipt = {}
for row, cid in zip(state["pendingReview"], ("a" * 32, "b" * 32)):
    row["candidateId"] = cid


def fake_call(path, payload=None, timeout=120):
    calls.append((path, payload))
    if "api/version" in path:
        return 200, {"features": ["reviewCandidateId"]}
    if "review_done" in path:
        import hashlib
        receipt.update(requestHash=hashlib.sha256(json.dumps(payload, ensure_ascii=False,
                                                            sort_keys=True).encode("utf-8")).hexdigest(),
                       verdict="BUY", reviewedAt=now)
        return 0, "timed out"
    if "review_receipt" in path:
        return 200, {"review": receipt if path.endswith("b" * 32) else None}
    return 200, json.loads(json.dumps(state))


I.call = fake_call
import _forward_validation
_forward_validation.observe = lambda *args, **kwargs: None
I._tech = lambda code: (dict(TECH, ret20=38.0) if code == "usAAPL" else dict(TECH))
items = [
    {"account": "us", "code": "usAAPL", "verdict": "BUY", "confidence": 75, "action": "buy",
     "ruleSet": "R-set-v33", "metrics": {"delta": 3.0, "r1": ["多头排列", "相对强度高"], "r1Count": 2},
     "note": "多头排列+相对强度高，R1 达标。【R1命中:多头排列+相对强度高】"},
    {"account": "us", "code": "usMSFT", "verdict": "BUY", "confidence": 75, "action": "buy",
     "ruleSet": "R-set-v33", "metrics": {"delta": 3.0, "r1": ["多头排列", "相对强度高"], "r1Count": 2},
     "note": "多头排列+相对强度高，R1 达标。【R1命中:多头排列+相对强度高】"},
]
for item, row in zip(items, state["pendingReview"]):
    item["candidateId"] = row["candidateId"]
rp = os.path.join(tmp, "reviews.json")
json.dump(items, open(rp, "w", encoding="utf-8"), ensure_ascii=False)
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    rc = I.review(rp)
out = buf.getvalue()
posts = [c for c in calls if "review_done" in c[0]]
chk("R41 候选被硬拦截、未发 POST", len(posts) == 1 and posts[0][1]["code"] == "usMSFT", out)
chk("拦截输出含 ⛔ 硬拦截", "硬拦截 usAAPL" in out, out)
chk("POST 超时但回读已落库 → 视为成功", "已落库" in out and "回读" in out, out)
chk("写回计数 1 成功 / 1 失败（拦截）", "1 成功 / 1 失败" in out, out)
chk("待写回标记已清空", json.load(open(I.PENDING_FILE, encoding="utf-8")) == [])
rows = [json.loads(x) for x in open(I.SUBMIT_LOG, encoding="utf-8") if x.strip()]
chk("提交留痕两行：拦截 + 落库", len(rows) == 2 and rows[0].get("blocked") == "R41"
    and rows[1]["ok"] is True and rows[1]["readback"]["landed"] is True, rows)
ok, n, bad, why = C.verify(I.SUBMIT_LOG)
chk("提交留痕哈希链完整", ok and n == 2, (ok, n, why))

# 遗留 pending：下次启动回读，不重发
chk("回执指纹不符不能确认落库", I._readback("us", "b" * 32, "other")["landed"] is False)
json.dump([{"id": "x", "account": "us", "code": "usmsft", "verdict": "BUY", "ts": now,
            "candidateId": "b" * 32, "requestHash": receipt["requestHash"]}],
          open(I.PENDING_FILE, "w", encoding="utf-8"))
calls.clear()
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    I.review(rp)
out = buf.getvalue()
chk("遗留 pending 回读并提示已落库", "遗留待确认" in out and "已落库" in out, out)

print("合计 PASS %d / FAIL %d" % (_p, _f))
sys.exit(1 if _f else 0)
