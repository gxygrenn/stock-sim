# -*- coding: utf-8 -*-
"""信号台账 + 前向日K后验评估 + 按 ruleSet 分桶统计（2026-12-08）。

要解决的老问题：
  · 「被否误杀归因」靠收盘复盘人工翻日志，且改 R 门槛（3→2.5、12%→16%）后新旧口径
    混在一起统计（R4 来源证据：艾伯维同票同日两套尺子）；
  · 现在每条结论（含 HOLD/avoid）落 signalLedger，按 1/3/5/10 根前向 bar 幂等评估，
    统计按 ruleSet 分桶、样本不足只报计数——口径变了就升版，旧结论不参与新统计。
"""
import os
import sys
from datetime import datetime, timedelta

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


def mk_bars(n, base=100.0, step=1.0, start=datetime(2026, 11, 1)):
    """日K=(date, open, close, high, low, vol)，close 逐根 +step。"""
    out, d = [], start
    for i in range(n):
        c = base + step * i
        out.append((d.strftime("%Y-%m-%d"), c - 0.5, c, c + 1.0, c - 1.0, 1000))
        d += timedelta(days=1)
    return out


def mk_state():
    server.set_account("cn_conservative")
    s = server.default_state("cn_conservative")
    s["signalLedger"] = []
    return s


def mk_entry(s, code="sh600000", action="buy", direction="买入", rule_set="R-set-v33",
             anchor="2026-11-21", price=120.0, engine=None):
    norm = {"code": code, "action": action, "decisionType": R.ACTION_TO_TYPE[action],
            "ruleSet": rule_set, "verdict": "BUY" if action in ("buy", "add") else "HOLD",
            "confidence": 70, "rules": ["R1命中"], "veto": "", "exempt": "",
            "qtyMode": None, "metrics": {"delta": 3.0, "r1": ["多头排列"], "r1Count": 1},
            "reviewedAt": anchor + " 10:00:00"}
    return R.ledger_append(s, norm, {"name": "测试股", "direction": direction,
                                     "queuedAt": anchor + " 09:40:00"},
                           price, {"signalLedgerMax": 600}) if engine is None else \
        _force_engine(s, norm, direction, anchor, price, engine, rule_set)


def _force_engine(s, norm, direction, anchor, price, engine, rule_set):
    e = R.ledger_append(s, norm, {"name": "测试股", "direction": direction,
                                  "queuedAt": anchor + " 09:40:00"}, price, {})
    e["engineVersion"] = engine
    return e


print("一、台账写入：幂等 + 条数上限")
s = mk_state()
e1 = mk_entry(s)
chk("落一条", len(s["signalLedger"]) == 1)
chk("记了评审时价格与锚定日",
    e1["priceAtReview"] == 120.0 and e1["anchorDate"] == "2026-11-21", str(e1)[:120])
chk("带 engineVersion", e1["engineVersion"] == R.SIGNAL_ENGINE_VERSION)
e2 = mk_entry(s, code="sh600001")
chk("不同标的不去重", len(s["signalLedger"]) == 2)
chk("signalSeq 递增", s.get("signalSeq") == 2, str(s.get("signalSeq")))
for i in range(700):
    mk_entry(s, code="sh6%05d" % i)
chk("台账按 signalLedgerMax 截断", len(s["signalLedger"]) <= 600,
    str(len(s["signalLedger"])))

print("二、后验评估：前向 bar 收益 / hit-miss / 中性带")
s = mk_state()
bars = mk_bars(30)                     # close: 100,101,...,129；锚定 idx=20 → close 120
server.fetch_kline = lambda code, n=60: bars
e = mk_entry(s, action="buy", anchor=bars[20][0], price=120.0)
cfg = {"signalEvalHorizons": [1, 3, 5, 10], "signalNeutralBandPct": 2.0}
res = R.eval_signal_outcomes(s, cfg)
chk("评估跑到了这条（10 根 bar 不足 → 记 unable 等补数据）",
    res["scanned"] == 1 and res["unable"] == 1, str(res))
o1 = e["outcomes"]["1"]
chk("1 根 bar 收益正确（120→121 = +0.833%）",
    abs(o1["ret"] - (121 / 120 - 1) * 100) < 0.01, str(o1))
chk("1 根 bar 落在中性带内 → neutral", o1["result"] == "neutral", str(o1))
o5 = e["outcomes"]["5"]
chk("5 根 bar 收益 +4.17% → hit", o5["result"] == "hit" and abs(o5["ret"] - 4.167) < 0.01,
    str(o5))
chk("10 根 bar 数据不足 → unable 且可恢复",
    e["outcomes"]["10"]["evalStatus"] == "unable"
    and e["outcomes"]["10"]["unableReason"] == "insufficient_forward_bars"
    and e["status"] == "pending", str(e["outcomes"]["10"]))
chk("MFE/MAE 有值", o5["mfe"] is not None and o5["mae"] is not None, str(o5))

# 数据补齐后重跑：只补缺口，不重算已完成的
bars2 = mk_bars(40)
server.fetch_kline = lambda code, n=60: bars2
res = R.eval_signal_outcomes(s, cfg)
chk("重跑后 10 根 bar 补齐", e["outcomes"]["10"]["evalStatus"] == "ok", str(e["outcomes"]["10"]))
chk("重跑不覆盖已有结果", e["outcomes"]["5"]["forwardClose"] == 125.0, str(e["outcomes"]["5"]))
chk("全部完成 → status=done", e["status"] == "done")

print("三、方向映射：hold=not_down / sell=not_up / watch 不可评估")
s = mk_state()
server.fetch_kline = lambda code, n=60: mk_bars(40, base=100.0, step=-1.0)   # 一路下跌
eh = mk_entry(s, code="sh600002", action="hold", anchor=mk_bars(40, step=-1.0)[20][0])
es = mk_entry(s, code="sh600003", action="sell", anchor=mk_bars(40, step=-1.0)[20][0])
ew = mk_entry(s, code="sh600004", action="watch", anchor=mk_bars(40, step=-1.0)[20][0])
R.eval_signal_outcomes(s, cfg)
chk("下跌中 hold → miss", eh["outcomes"]["5"]["result"] == "miss", str(eh["outcomes"]["5"]))
chk("下跌中 sell → hit", es["outcomes"]["5"]["result"] == "hit", str(es["outcomes"]["5"]))
chk("watch 非方向性 → 终态 unable",
    ew["outcomes"]["5"]["unableReason"] == "non_directional_action" and ew["status"] == "done")

print("四、绝不编造行情：取数失败 / 无锚定 bar")
s = mk_state()
def boom(code, n=60):
    raise RuntimeError("源 501")
server.fetch_kline = boom
e = mk_entry(s)
res = R.eval_signal_outcomes(s, cfg)
chk("取数异常记 errors、不写 outcome", res["errors"] == 1 and not e["outcomes"], str(res))
server.fetch_kline = lambda code, n=60: mk_bars(20)   # 最后一根 2026-11-20 < 锚定日
e2 = mk_entry(s, code="sh600005", anchor="2026-12-01")
R.eval_signal_outcomes(s, cfg)
chk("无锚定 bar → 终态 unable", e2["outcomes"]["5"]["unableReason"] == "no_anchor_bar"
    and e2["status"] == "done", str(e2["outcomes"]["5"]))

print("五、引擎版本隔离（改口径必须升版，旧结论不参与新统计）")
s = mk_state()
server.fetch_kline = lambda code, n=60: mk_bars(40)
old = _force_engine(s, {"code": "sh600006", "action": "buy", "decisionType": "buy",
                        "ruleSet": "R-set-v31", "verdict": "BUY", "confidence": 70,
                        "rules": [], "veto": "", "exempt": "", "qtyMode": None,
                        "metrics": {}, "reviewedAt": "2026-11-21 10:00:00"},
                    "买入", "2026-11-21", 120.0, "signal-outcome-v0", "R-set-v31")
new = mk_entry(s, code="sh600007", anchor="2026-11-21")
res = R.eval_signal_outcomes(s, cfg)
chk("旧引擎版本被跳过", res["skipped"] == 1 and not old["outcomes"], str(res))
chk("新引擎版本正常评估", new["outcomes"]["5"]["evalStatus"] == "ok")

print("六、统计：按 ruleSet 分桶 + 样本不足只报计数 + 误杀归因")
s = mk_state()
server.fetch_kline = lambda code, n=60: mk_bars(40)
for i in range(5):
    mk_entry(s, code="sh601%03d" % i, action="buy", anchor="2026-11-21")
R.eval_signal_outcomes(s, cfg)
st = R.review_stats(s, cfg, horizon=5)
b = st["byAction"].get("R-set-v33|buy") or {}
chk("样本 5 条 < 30 → hitRate 为 None", b.get("hitRate") is None and b.get("insufficient") is True,
    str(b))
chk("counts 照常给出", b.get("total") == 5 and b.get("ok") == 5, str(b))

s = mk_state()
for i in range(40):
    mk_entry(s, code="sh602%03d" % i, action="buy", anchor="2026-11-21")
for i in range(40):
    mk_entry(s, code="sh603%03d" % i, action="avoid", direction="买入", anchor="2026-11-21")
R.eval_signal_outcomes(s, cfg)
st = R.review_stats(s, cfg, horizon=5)
b = st["byAction"].get("R-set-v33|buy") or {}
chk("样本 40 条 → hitRate 有值", b.get("hitRate") is not None and b.get("insufficient") is False,
    str(b))
vc = st["vetoCost"]
chk("误杀归因：买入候选被 avoid 的后续涨幅可统计",
    vc["total"] == 40 and vc["evaluated"] == 40 and vc["avgRet"] is not None, str(vc))
chk("误杀口径只算买入方向未买入的票",
    vc["missedGainCount"] + vc["missedLossCount"] <= vc["evaluated"], str(vc))
st2 = R.review_stats(s, cfg, rule_set="R-set-v99", horizon=5)
chk("按 ruleSet 过滤生效", st2["total"] == 0, str(st2["total"]))

print("\n结果：PASS %d / FAIL %d" % (_p, _f))
sys.exit(1 if _f else 0)
