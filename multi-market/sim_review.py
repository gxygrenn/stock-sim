# -*- coding: utf-8 -*-
"""评审结论结构化契约 + 落库前确定性护栏 + 信号台账与后验评估。

2026-12-08 落地（借鉴 DSA 的三处做法，对应本项目三个老问题）：

① 八态 action + 三态 decision_type 桥接
   过去只有 BUY/SELL/HOLD，「减半」只能靠 note 里的【R23减半】字符串被执行端识别
   （2026-11-27 cnc 迈瑞因此被整仓清掉）。现在方向与数量语义分开：
   action=buy/add/hold/watch/reduce/sell/avoid/alert，decisionType 仍只有 buy/hold/sell
   供统计与执行端使用。

② 落库前确定性护栏
   R3（note 必须可追溯）、R4（六项分量封闭清单）、R30（权重必须写基数）、R32（同日回买
   必须同屏留证）过去全靠评审自觉 + 复盘抽查。现在写成纯函数校验：执行类结论
   （buy/sell）缺必填字段直接拒收，**不写队列、不写 reviewed 冷却**——写不进去还把票
   打进 60 分钟冷却是二次伤害。HOLD 类只记 warning，不阻断。

③ 信号台账 + 幂等后验评估
   每条结论（含 HOLD/avoid）都落 signalLedger，按前向日K算 1/3/5/10 根 bar 的收益与
   hit/miss；统计按 ruleSet 分桶（改 R 规则必须升版，否则新旧口径混算），
   样本不足只报 counts、不报命中率——「被否误杀归因」从此自动跑，不再靠人工读日志。
   参考：DSA 的 DecisionSignal / decision_signal_outcomes / factor-contract 双版本。
"""

import json
import os
import re
import sys
import threading
import time
import urllib.request
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import server  # noqa: E402


# ---------------------------------------------------------------- 版本
SCHEMA_VERSION = "review-schema-v1"
# 评审规则集版本：与盘中引擎 prompt 的 R 条目版本对齐。**改任何 R 规则的判定口径必须升版**
# （如 R1 门槛 3→2.5、R24 12%→16%），否则新旧口径的归因会被混在一起统计
# ——这正是 R4 来源证据（艾伯维同票同日两套尺子）污染归因基线的根治办法。
RULE_SET_VERSION = "R-set-v33"
SIGNAL_ENGINE_VERSION = "signal-outcome-v1"


# ---------------------------------------------------------------- 动作分类
ACTIONS = ("buy", "add", "hold", "watch", "reduce", "sell", "avoid", "alert")
ACTION_TO_TYPE = {"buy": "buy", "add": "buy", "hold": "hold", "watch": "hold",
                  "reduce": "sell", "sell": "sell", "avoid": "hold", "alert": "hold"}
ACTION_LABEL = {"buy": "买入", "add": "加仓", "hold": "持有", "watch": "观望",
                "reduce": "减仓", "sell": "卖出", "avoid": "回避", "alert": "风险预警"}
VERDICTS = ("BUY", "SELL", "HOLD")
VERDICT_TO_TYPE = {"BUY": "buy", "SELL": "sell", "HOLD": "hold"}
QTY_MODES = ("half", "partial", "clear")

# R1 六项强势分量：封闭清单（R4）。清单外表述（买压偏强/资金面强特征/振幅健康…）
# 一律不得计入，出现在 r1 里直接判违规。
R1_COMPONENTS = ("多头排列", "相对强度高", "20日新高", "放量上涨", "阳线突破", "龙虎榜主力净买")

# 后验评估：动作 -> 预期方向（watch/alert 非方向性，不可评估）
EXPECT_DIRECTION = {"buy": "up", "add": "up", "hold": "not_down",
                    "reduce": "not_up", "sell": "not_up", "avoid": "not_up"}


_TAG_RE = re.compile(r"【([^】]{1,60})】")
_PCT_WORD_RE = re.compile(r"(仓位|权重|占比|剩余额度|总仓位|行业权重)[^。；\n]{0,20}?\d+(\.\d+)?%")
_R1_TAG_RE = re.compile(r"^R1命中[:：](.+)$")
_REBUY_HINT_RE = re.compile(r"(回买|回补|买回)")
# R32 要求 note 同屏写出「卖价/现价/溢价」；这里把它解析回结构化字段，
# 让「写了但没写进字段」的评审不被误拒，而「压根没写」的仍然拦下。
_REBUY_TRIPLE_RE = re.compile(
    r"卖(?:出)?价?\s*([0-9]+(?:\.[0-9]+)?)\s*[/／、,，\s]\s*现价?\s*([0-9]+(?:\.[0-9]+)?)"
    r"\s*[/／、,，\s]\s*(?:溢价)?\s*([+-]?[0-9]+(?:\.[0-9]+)?)\s*%")
_REBUY_SELL_RE = re.compile(r"卖(?:出)?价\s*([0-9]+(?:\.[0-9]+)?)")
_REBUY_PRICE_RE = re.compile(r"现价\s*([0-9]+(?:\.[0-9]+)?)")


def _num(v):
    """宽松取数：非有限值一律 None，绝不编造。"""
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if f != f or f in (float("inf"), float("-inf")):
        return None
    return f


def parse_rule_tags(note):
    """把 note 里的【R…】标记解析成 [{tag, arg}]，供结构化字段兜底。"""
    out = []
    for m in _TAG_RE.finditer(note or ""):
        body = (m.group(1) or "").strip()
        if not body:
            continue
        if ":" in body or "：" in body:
            head, _, arg = body.replace("：", ":", 1).partition(":")
            out.append({"tag": head.strip(), "arg": arg.strip()})
        else:
            out.append({"tag": body, "arg": ""})
    return out


def _r1_from_tags(tags):
    """从【R1命中:多头排列+相对强度高】解析分量列表（tag 与 arg 已由 parse_rule_tags 拆开）。"""
    for t in tags:
        head = (t.get("tag") or "").strip()
        if not head.startswith("R1命中"):
            continue
        raw = re.split(r"[+、,，/]", t.get("arg") or "")
        return [x.strip() for x in raw if x.strip()]
    return None


def _qty_mode_from_tags(tags):
    for t in tags:
        head = t.get("tag") or ""
        if head.startswith("R23减半"):
            return "half"
        if head.startswith("R15清仓腾位"):
            return "clear"
        if head.startswith("R15席位未释放"):
            return "partial"
    return None


def _exempt_from_tags(tags):
    for t in tags:
        if "豁免" in (t.get("tag") or ""):
            return "%s:%s" % (t.get("tag"), t.get("arg"))
    return ""


def normalize_action(action, verdict):
    """返回 (action, decision_type, violation_or_None)。"""
    v = (verdict or "").strip().upper()
    a = (action or "").strip().lower()
    if a:
        if a not in ACTIONS:
            return a, VERDICT_TO_TYPE.get(v, "hold"), {
                "code": "bad_action", "hard": True,
                "msg": "action=%s 不在八态清单 %s 内" % (a, "/".join(ACTIONS))}
        dt = ACTION_TO_TYPE[a]
        if v in VERDICTS and VERDICT_TO_TYPE[v] != dt:
            return a, dt, {"code": "action_verdict_mismatch", "hard": True,
                           "msg": "verdict=%s 与 action=%s 方向不一致" % (v, a)}
        return a, dt, None
    if v not in VERDICTS:
        return "", "hold", {"code": "bad_verdict", "hard": True,
                            "msg": "verdict=%s 必须是 BUY/SELL/HOLD" % (v or "空")}
    a = {"BUY": "buy", "SELL": "sell", "HOLD": "hold"}[v]
    return a, VERDICT_TO_TYPE[v], None


def _rebuy_from_note(note):
    """从 note 文本里解析「卖价/现价/溢价」三数字（R32 留证）。取不到返回 None。"""
    m = _REBUY_TRIPLE_RE.search(note or "")
    if m:
        sp, px = _num(m.group(1)), _num(m.group(2))
        if sp and px and sp > 0 and px > 0:
            return {"sellPrice": sp, "price": px,
                    "premiumPct": round((px / sp - 1) * 100, 3)}
    ms, mp = _REBUY_SELL_RE.search(note or ""), _REBUY_PRICE_RE.search(note or "")
    if ms and mp:
        sp, px = _num(ms.group(1)), _num(mp.group(1))
        if sp and px and sp > 0 and px > 0:
            return {"sellPrice": sp, "price": px,
                    "premiumPct": round((px / sp - 1) * 100, 3)}
    return None


def validate_review(req, cfg, queue_item=None):
    """落库前确定性校验。返回 dict(ok, violations, warnings, norm)。

    纯函数：不读盘、不改状态。调用方按 should_reject() 决定是否拒收。
    """
    cfg = cfg or {}
    req = req or {}
    violations, warnings = [], []

    def add(code, msg, hard=False):
        violations.append({"code": code, "msg": msg, "hard": hard})

    code = (req.get("code") or "").strip()
    if not code:
        add("missing_code", "缺 code", True)
    verdict = (req.get("verdict") or "").strip().upper()[:8]
    note = (req.get("note") or "")[:400]
    action, dtype, bad = normalize_action(req.get("action"), verdict)
    if bad:
        add(bad["code"], bad["msg"], bad["hard"])

    try:
        conf = int(req.get("confidence") or 0)
    except Exception:
        conf = 0
    if not (0 <= conf <= 100):
        add("confidence_out_of_range", "confidence=%s 必须在 0~100" % conf, True)
        conf = max(0, min(100, conf))

    tags = parse_rule_tags(note)
    rules = [t["tag"] for t in tags]

    # ---- 规则集版本：显式字段 > config > 常量；缺 config 且缺字段才算违规 ----
    rule_set = (req.get("ruleSet") or cfg.get("ruleSetVersion") or "").strip()
    if not rule_set:
        add("missing_rule_set", "缺 ruleSet（评审规则集版本），归因无法分桶")

    # ---- metrics ----
    m_in = req.get("metrics") if isinstance(req.get("metrics"), dict) else {}
    delta = _num(m_in.get("delta"))
    if delta is None and queue_item is not None:
        delta = _num(queue_item.get("delta"))
    r1 = m_in.get("r1")
    if r1 is None:
        r1 = _r1_from_tags(tags)
    if isinstance(r1, str):
        r1 = [x.strip() for x in re.split(r"[+、,，/]", r1) if x.strip()]
    if r1 is None:
        r1 = []
    if not isinstance(r1, list):
        add("bad_r1", "metrics.r1 必须是分量名数组")
        r1 = []
    r1 = [str(x).strip() for x in r1 if str(x).strip()]
    unknown = [x for x in r1 if x not in R1_COMPONENTS]
    if unknown:
        add("r1_component_not_in_closed_list",
            "R1 分量 %s 不在封闭清单内（R4：清单外表述不得计入）" % "/".join(unknown), True)
    r1 = [x for x in r1 if x in R1_COMPONENTS]
    r1_count = m_in.get("r1Count")
    r1_count = int(r1_count) if isinstance(r1_count, int) and not isinstance(r1_count, bool) else len(r1)
    if r1_count != len(r1):
        add("r1_count_mismatch", "r1Count=%d 与 r1 实际 %d 项不一致" % (r1_count, len(r1)))

    metrics = {"delta": delta, "r1": r1, "r1Count": len(r1),
               "volRatio": _num(m_in.get("volRatio")),
               "ret20": _num(m_in.get("ret20")),
               "pct": _num(m_in.get("pct")),
               "weightPct": _num(m_in.get("weightPct"))}

    veto = str(req.get("veto") or "")[:120]
    exempt = str(req.get("exempt") or "")[:120] or _exempt_from_tags(tags)
    weight_base = str(req.get("weightBase") or "")[:160]

    qty_mode = (req.get("qtyMode") or "").strip().lower() or _qty_mode_from_tags(tags)
    if qty_mode and qty_mode not in QTY_MODES:
        add("bad_qty_mode", "qtyMode=%s 必须是 half/partial/clear" % qty_mode)
        qty_mode = None
    seat_effect = (req.get("seatEffect") or "").strip().lower()
    if seat_effect and seat_effect not in ("clear", "partial"):
        add("bad_seat_effect", "seatEffect=%s 必须是 clear/partial" % seat_effect)
        seat_effect = ""
    if not seat_effect and qty_mode:
        seat_effect = "clear" if qty_mode == "clear" else "partial"

    # ---- 回买留证（R32 / R17 / R20 / R25 的共同前置）----
    rb_in = req.get("rebuy") if isinstance(req.get("rebuy"), dict) else None
    rebuy = None
    if rb_in is not None:
        sp = _num(rb_in.get("sellPrice"))
        px = _num(rb_in.get("price"))
        if sp is None or px is None or sp <= 0 or px <= 0:
            add("rebuy_missing_evidence",
                "rebuy 必须同时给出 sellPrice 与 price（R32 留证）")
        else:
            rebuy = {"sellPrice": sp, "price": px,
                     "premiumPct": round((px / sp - 1) * 100, 3)}
    elif _REBUY_HINT_RE.search(note):
        rebuy = _rebuy_from_note(note)
        if rebuy is None:
            add("rebuy_missing_evidence",
                "note 提到回买/回补但没写出「卖价/现价/溢价」三数字（R32 留证）")

    # ---- 价格计划自洽（借鉴 DSA 护栏）----
    pp_in = req.get("pricePlan") if isinstance(req.get("pricePlan"), dict) else {}
    price_plan = {k: _num(pp_in.get(k)) for k in
                  ("entryLow", "entryHigh", "stopLoss", "targetPrice")}
    price_plan = {k: v for k, v in price_plan.items() if v is not None}
    if price_plan:
        el, eh = price_plan.get("entryLow"), price_plan.get("entryHigh")
        sl, tp = price_plan.get("stopLoss"), price_plan.get("targetPrice")
        if el is not None and eh is not None and el > eh:
            add("entry_range_invalid", "entryLow %.3f > entryHigh %.3f" % (el, eh), True)
        if sl is not None and tp is not None and sl >= tp:
            add("stop_loss_not_below_target_price", "止损 %.3f 不低于目标价 %.3f" % (sl, tp), True)
        if sl is not None and eh is not None and sl >= eh:
            add("stop_loss_not_below_entry_high", "止损 %.3f 不低于入场上沿 %.3f" % (sl, eh), True)
        elif sl is not None and eh is None and el is not None and sl >= el:
            add("stop_loss_not_below_entry_high", "止损 %.3f 不低于入场价 %.3f" % (sl, el), True)
        if tp is not None and el is not None and tp <= el:
            add("target_price_not_above_entry_low", "目标价 %.3f 不高于入场下沿 %.3f" % (tp, el), True)

    exec_action = dtype in ("buy", "sell")

    # ---- 执行类必填 ----
    if exec_action:
        if delta is None:
            add("missing_metrics_delta", "执行类结论必须给 metrics.delta")
        if dtype == "buy":
            if not r1:
                add("missing_r1_components",
                    "买入必须给出 metrics.r1（命中分量；note 写【R1命中:…】亦可）")
            elif len(r1) < 2 and not exempt:
                add("buy_without_r1_support",
                    "买入仅命中 %d 项 R1 分量且无豁免标记，按 R1 不应直接放行" % len(r1))
        else:
            if not qty_mode:
                if bool(cfg.get("reviewStrictQtyMode", False)):
                    add("missing_qty_mode",
                        "卖出/减仓必须给 qtyMode=half/partial/clear（R15 数量口径）")
                else:
                    # 执行端对普通 SELL 按 sellPct 部分卖出，如实标注为 partial，
                    # 不因为「没写字段」把一笔合规卖出挡在门外（note 标记仍优先）
                    qty_mode = "partial"
                    warnings.append({"code": "qty_mode_defaulted_partial", "hard": False,
                                     "msg": "未给 qtyMode，按执行端 sellPct 口径记为 partial"})
            if not rules and not str(req.get("sellReason") or "").strip():
                add("missing_sell_rule",
                    "卖出必须给 R 标记（note 末尾【R8/R10/R13/R14/R18/R23/R31…】）或 sellReason")
    if not seat_effect and qty_mode:
        seat_effect = "clear" if qty_mode == "clear" else "partial"

    # ---- R30：note 里出现仓位/权重百分比必须写清基数 ----
    if _PCT_WORD_RE.search(note) and not weight_base:
        if bool(cfg.get("reviewStrictWeightBase", False)):
            add("missing_weight_base",
                "note 出现仓位/权重百分比但未给 weightBase（R30：必须写清分母口径）")
        else:
            warnings.append({"code": "missing_weight_base", "hard": False,
                             "msg": "note 有仓位/权重百分比但未给 weightBase（R30）"})

    if not exec_action:
        # 非执行类：违规降级为 warning，不阻断评审
        warnings.extend(violations)
        violations = []

    norm = {
        "code": code, "verdict": verdict, "confidence": conf, "note": note,
        "action": action, "actionLabel": ACTION_LABEL.get(action, ""),
        "decisionType": dtype, "ruleSet": rule_set, "rules": rules,
        "metrics": metrics, "qtyMode": qty_mode, "seatEffect": seat_effect,
        "veto": veto, "exempt": exempt, "weightBase": weight_base,
        "rebuy": rebuy, "pricePlan": price_plan or None,
        "schemaVersion": SCHEMA_VERSION,
    }
    return {"ok": not violations, "violations": violations, "warnings": warnings, "norm": norm}


def should_reject(result, cfg):
    """是否拒收。硬违规（结构错）在严格模式下无条件拒；执行类违规一律拒。"""
    cfg = cfg or {}
    if not bool(cfg.get("reviewStrict", True)):
        return False
    viol = result.get("violations") or []
    if not viol:
        return False
    if any(v.get("hard") for v in viol):
        return True
    return (result.get("norm") or {}).get("decisionType") in ("buy", "sell")


# ---------------------------------------------------------------- 信号台账
def ledger_append(s, norm, queue_item, price_at_review, cfg):
    """每条评审结论（含 HOLD/avoid）落一条信号台账，供后验评估与误杀归因。"""
    cfg = cfg or {}
    led = s.setdefault("signalLedger", [])
    try:
        cap = int(cfg.get("signalLedgerMax", 600) or 600)
    except Exception:
        cap = 600
    it = queue_item or {}
    try:
        seq = int(s.get("signalSeq", 0) or 0) + 1
    except Exception:
        seq = len(led) + 1
    s["signalSeq"] = seq
    entry = {
        "id": "%s|%s|%s|#%d" % (norm.get("code"), (it.get("queuedAt") or "")[:19],
                                (norm.get("reviewedAt") or "")[:19], seq),
        "code": norm.get("code"), "name": it.get("name"),
        "candidateId": it.get("candidateId"),
        "direction": it.get("direction"),
        "action": norm.get("action"), "decisionType": norm.get("decisionType"),
        "ruleSet": norm.get("ruleSet"), "engineVersion": SIGNAL_ENGINE_VERSION,
        "verdict": norm.get("verdict"), "confidence": norm.get("confidence"),
        "rules": norm.get("rules") or [], "veto": norm.get("veto"),
        "exempt": norm.get("exempt"), "qtyMode": norm.get("qtyMode"),
        "metrics": norm.get("metrics") or {},
        "priceAtReview": round(float(price_at_review), 4) if price_at_review else None,
        "reviewedAt": norm.get("reviewedAt"),
        "anchorDate": (norm.get("reviewedAt") or "")[:10],
        "outcomes": {}, "status": "pending",
    }
    # 幂等：同 id 不重复写
    for old in led:
        if old.get("id") == entry["id"]:
            return old
    led.append(entry)
    s["signalLedger"] = led[-cap:]
    return entry


def _judge(expected, ret, band):
    if expected == "up":
        return "hit" if ret >= band else ("miss" if ret <= -band else "neutral")
    if expected == "not_down":
        return "hit" if ret >= -band else "miss"
    if expected == "not_up":
        return "hit" if ret <= band else "miss"
    return None


def eval_signal_outcomes(s, cfg, max_items=80):
    """按前向日K做幂等后验评估。取不到数据一律记 unable，绝不编造行情。"""
    cfg = cfg or {}
    led = s.get("signalLedger") or []
    horizons = cfg.get("signalEvalHorizons") or [1, 3, 5, 10]
    try:
        horizons = [int(h) for h in horizons if int(h) > 0]
    except Exception:
        horizons = [1, 3, 5, 10]
    band = _num(cfg.get("signalNeutralBandPct"))
    band = 2.0 if band is None else band
    summary = {"scanned": 0, "evaluated": 0, "unable": 0, "skipped": 0, "errors": 0,
               "engineVersion": SIGNAL_ENGINE_VERSION}
    for e in led:
        if summary["scanned"] >= max_items:
            break
        if e.get("engineVersion") != SIGNAL_ENGINE_VERSION:
            summary["skipped"] += 1
            continue
        if e.get("status") == "done":
            summary["skipped"] += 1
            continue
        summary["scanned"] += 1
        action = e.get("action")
        expected = EXPECT_DIRECTION.get(action)
        outs = e.setdefault("outcomes", {})
        if not expected:
            for h in horizons:
                outs[str(h)] = {"evalStatus": "unable", "unableReason": "non_directional_action"}
            e["status"] = "done"
            summary["unable"] += 1
            continue
        try:
            bars = server.fetch_kline(e.get("code"), 60)
        except Exception as exc:
            e["lastEvalError"] = str(exc)[:80]
            summary["errors"] += 1
            continue
        if not bars:
            e["lastEvalError"] = "no_kline"
            summary["errors"] += 1
            continue
        anchor_date = e.get("anchorDate") or ""
        idx = next((i for i, b in enumerate(bars) if str(b[0]) >= anchor_date), None)
        if idx is None:
            for h in horizons:
                outs[str(h)] = {"evalStatus": "unable", "unableReason": "no_anchor_bar"}
            e["status"] = "done"
            summary["unable"] += 1
            continue
        anchor_close = _num(bars[idx][2])
        if not anchor_close or anchor_close <= 0:
            for h in horizons:
                outs[str(h)] = {"evalStatus": "unable", "unableReason": "bad_anchor_price"}
            e["status"] = "done"
            summary["unable"] += 1
            continue
        pending = 0
        for h in horizons:
            key = str(h)
            old = outs.get(key)
            if isinstance(old, dict) and old.get("evalStatus") == "ok":
                continue
            if idx + h >= len(bars):
                outs[key] = {"evalStatus": "unable", "unableReason": "insufficient_forward_bars"}
                pending += 1          # 可恢复：数据补齐后重跑
                continue
            close_h = _num(bars[idx + h][2])
            if not close_h or close_h <= 0:
                outs[key] = {"evalStatus": "unable", "unableReason": "bad_forward_price"}
                pending += 1
                continue
            win = bars[idx + 1: idx + h + 1]
            ret = (close_h / anchor_close - 1) * 100
            mfe = (max(_num(b[3]) or 0 for b in win) / anchor_close - 1) * 100 if win else None
            mae = (min(_num(b[4]) or 0 for b in win) / anchor_close - 1) * 100 if win else None
            outs[key] = {"evalStatus": "ok", "ret": round(ret, 3),
                         "mfe": round(mfe, 3) if mfe is not None else None,
                         "mae": round(mae, 3) if mae is not None else None,
                         "expected": expected, "result": _judge(expected, ret, band),
                         "anchorClose": round(anchor_close, 4),
                         "forwardClose": round(close_h, 4)}
        e["status"] = "pending" if pending else "done"
        if pending:
            summary["unable"] += 1
        else:
            summary["evaluated"] += 1
    return summary


def _bucket_key(e, by):
    if by == "action":
        return "%s|%s" % (e.get("ruleSet") or "?", e.get("action") or "?")
    return "%s|%s" % (e.get("ruleSet") or "?", e.get("decisionType") or "?")


def review_stats(s, cfg, rule_set=None, min_sample=None, horizon=5):
    """按 ruleSet 分桶的命中率统计；样本不足只报 counts，指标返回 None。"""
    cfg = cfg or {}
    try:
        ms = int(min_sample if min_sample is not None else cfg.get("signalMinSample", 30) or 30)
    except Exception:
        ms = 30
    led = [e for e in (s.get("signalLedger") or [])
           if e.get("engineVersion") == SIGNAL_ENGINE_VERSION
           and (not rule_set or e.get("ruleSet") == rule_set)]
    out = {"engineVersion": SIGNAL_ENGINE_VERSION, "minSample": ms,
           "horizon": horizon, "total": len(led), "byAction": {}, "byType": {},
           "vetoCost": {}}

    def agg(by):
        buckets = {}
        for e in led:
            k = _bucket_key(e, by)
            b = buckets.setdefault(k, {"total": 0, "ok": 0, "hit": 0, "miss": 0,
                                       "neutral": 0, "unable": 0, "_rets": []})
            b["total"] += 1
            o = (e.get("outcomes") or {}).get(str(horizon)) or {}
            if o.get("evalStatus") == "ok":
                b["ok"] += 1
                r = o.get("result")
                if r in ("hit", "miss", "neutral"):
                    b[r] += 1
                if o.get("ret") is not None:
                    b["_rets"].append(o["ret"])
            else:
                b["unable"] += 1
        for k, b in buckets.items():
            n = b["hit"] + b["miss"]
            rets = b.pop("_rets")
            b["insufficient"] = n < ms
            b["hitRate"] = round(b["hit"] / n * 100, 2) if n >= ms and n else None
            b["avgRet"] = round(sum(rets) / len(rets), 3) if len(rets) >= ms else None
            buckets[k] = b
        return buckets

    out["byAction"] = agg("action")
    out["byType"] = agg("type")

    # ---- 误杀归因：买入方向却没买（HOLD/avoid）的票，后来涨了多少 ----
    vc = [e for e in led if (e.get("direction") or "") == "买入"
          and e.get("decisionType") != "buy"]
    rets = []
    for e in vc:
        o = (e.get("outcomes") or {}).get(str(horizon)) or {}
        if o.get("evalStatus") == "ok" and o.get("ret") is not None:
            rets.append(o["ret"])
    out["vetoCost"] = {
        "total": len(vc), "evaluated": len(rets),
        "insufficient": len(rets) < ms,
        "avgRet": round(sum(rets) / len(rets), 3) if len(rets) >= ms else None,
        "missedGainCount": sum(1 for r in rets if r >= 3.0),
        "missedLossCount": sum(1 for r in rets if r <= -3.0),
        "note": "买入候选被 HOLD/avoid 后 %d 根 bar 的收益；样本不足 %d 条只报计数" % (horizon, ms),
    }
    return out
