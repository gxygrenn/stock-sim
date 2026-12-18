# -*- coding: utf-8 -*-
"""账户级风控只读模块（2026-12-10 新增）。

借鉴 tradermonty/claude-trading-skills 的三个「流程纪律」skill，落到本项目：
  circuit   <- drawdown-circuit-breaker   账户级熔断（日亏 / 连亏冷却 / 周月回撤）
  exposure  <- exposure-coach             暴露上限多维合成 + 市场状态 cap 压顶
  maemfe    <- trader-memory-core         持仓 episode 的最大不利/有利偏移

为什么需要：现有 R1~R33 全部挂在「单票」与「买入门槛」上——单票有止损（R8/R23）、
总仓位有上限（R21）、大盘有闸门（R12），但**没有「今天别做了」这个账户级闸门**，
也没有任何机制回答「止损/止盈阈值到底松了还是紧了」。

纪律（与盘中引擎一致）：
  只读。不调用 /api/reset、/api/config、/api/trade，不改服务端代码，
  不改任何交易/资金参数。所有输出都是**建议值**，不参与实际撮合。

用法：
  python _risk.py circuit  [--accounts cn_conservative,cn_aggressive]
  python _risk.py exposure
  python _risk.py maemfe   [--accounts ...]
  python _risk.py all
"""
import argparse
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _intraday as I

ACCOUNTS = ["cn_conservative", "cn_aggressive"]

# 熔断默认阈值（借鉴 drawdown-circuit-breaker 的默认值，未按本项目校准）
DEFAULT_CB = {
    "max_daily_loss_pct": 2.0,     # 当日已实现亏损 >= 账户 2% -> HALTED
    "losing_streak_n": 2,          # 连续 2 个终局亏损事件 -> COOLDOWN
    "cooldown_hours": 24.0,        # 冷却时长（自最近一次亏损离场起算）
    "weekly_drawdown_pct": 5.0,    # 本周已实现回撤 >= 5% -> HALTED
    "monthly_drawdown_pct": 8.0,   # 本月已实现回撤 >= 8% -> HALTED
}

INDEXES = [("sh000001", "上证指数"), ("sz399001", "深证成指"), ("sz399006", "创业板指")]


# ---------------------------------------------------------------- 取数

def _state(acc):
    st, s = I.call("/api/state?account=%s" % acc)
    if st != 200 or not isinstance(s, dict):
        return None
    return s


def _account_size(s):
    """账户总资产 = 现金 + shares>0 持仓市值（与 R30 口径一致）。"""
    cash = s.get("cash") or 0
    mv = sum((h.get("price") or 0) * (h.get("shares") or 0)
             for h in (s.get("holdings") or []) if (h.get("shares") or 0) > 0)
    return cash + mv, cash, mv


def _kline(code, n=250):
    """本地日 K，结构 (date, open, close, high, low, vol)；取不到返回 []。"""
    try:
        if getattr(I, "_SERVER", None) is None:
            sys.path.insert(0, os.path.join(
                os.path.dirname(os.path.abspath(__file__)), "multi-market"))
            import server as _srv
            I._SERVER = _srv
        return list(I._SERVER.fetch_kline(code, n) or [])
    except Exception:
        return []


def _clamp(x, lo, hi):
    return max(lo, min(hi, x))


def _next_weekday(d):
    nxt = d + datetime.timedelta(days=1)
    while nxt.weekday() >= 5:
        nxt += datetime.timedelta(days=1)
    return nxt


# ---------------------------------------------------------------- 熔断

def _cap_close_window(until, account):
    """熔断截止落在收盘前 30 分钟内 → 提前到收盘前 30 分钟（2026-12-18）。
    依据：12-17 cnc 冷却至 14:44:49，13:39 / 14:42 两轮复核时冷却未到期，
    到期后至收盘无新评审轮次 → 当日 0 成交；改后当日最后一轮即按已解禁处理。
    shortcut: us 按冬令时 05:00（北京）收盘，夏令时未区分，届时再升级。"""
    close = 5 * 60 if account == "us" else 15 * 60
    w = close - 30
    um = until.hour * 60 + until.minute
    if w <= um < close:
        return until.replace(hour=w // 60, minute=w % 60, second=0)
    return until


def _terminal_events(s):
    """把卖出成交按 (code, 日期) 聚合成「终局事件」。

    同票同日分批卖出在原 skill 里算一个 thesis 的终局；这里若不聚合，
    一次分三笔卖出的止损会把连亏计数虚增到 3。pnl 缺失/非有限值的记录
    单独收集，触发 fail-closed。

    2026-12-18：同时标注单笔平均亏损幅度（pnlPct）与是否全仓离场（full_exit），
    连亏只统计「全仓离场且亏损≥1%」的终局事件；部分减仓（浮亏减半/超配减仓/
    R23 减半）与 <1% 的微亏（移动止盈近乎打平）不计连亏、不重置冷却起点。
    依据：12-02~12-18 快照回放（_audit_tmp/_cb_sim_1218.py）。
    """
    trades = sorted([t for t in (s.get("trades") or []) if t.get("time")],
                    key=lambda x: x["time"])
    # 反向走一遍流水，还原每笔卖出后的剩余持股，用于判定全仓还是部分离场
    remain = {h.get("code"): h.get("shares", 0)
              for h in (s.get("holdings") or []) if h.get("shares", 0) > 0}
    after = {}
    for i in range(len(trades) - 1, -1, -1):
        t = trades[i]
        code = t.get("code") or ""
        cur = remain.get(code, 0)
        if t.get("side") == "卖出":
            after[i] = cur
            remain[code] = cur + (t.get("qty") or 0)
        elif t.get("side") == "买入":
            remain[code] = max(0, cur - (t.get("qty") or 0))
    groups, bad = {}, []
    for i, t in enumerate(trades):
        if t.get("side") != "卖出":
            continue
        pnl = t.get("pnl")
        tm = str(t.get("time") or "")
        code = t.get("code") or ""
        if (pnl is None or isinstance(pnl, bool) or not isinstance(pnl, (int, float))
                or pnl != pnl or len(tm) < 10):
            bad.append({"code": code, "name": t.get("name"), "time": tm, "pnl": pnl})
            continue
        key = (code, tm[:10])
        g = groups.setdefault(key, {"code": code, "name": t.get("name"),
                                    "date": tm[:10], "pnl": 0.0,
                                    "last_time": tm, "legs": 0,
                                    "pctSum": 0.0, "sharesAfter": 0})
        g["pnl"] += float(pnl)
        g["legs"] += 1
        g["pctSum"] += float(t.get("pnlPct") or 0.0)
        g["sharesAfter"] = max(g["sharesAfter"], after.get(i, 0))
        if tm > g["last_time"]:
            g["last_time"] = tm
    for g in groups.values():
        g["pnlPct"] = g["pctSum"] / max(1, g["legs"])
        g["full_exit"] = g["sharesAfter"] == 0
    return sorted(groups.values(), key=lambda x: x["last_time"]), bad


def circuit_breaker(s, cfg=None, as_of=None):
    """账户级熔断判定。只用**已实现**盈亏（卖出成交的 pnl），浮亏不计入。

    fail-closed：终局事件缺 pnl、账户总资产算不出来时返回 PARTIAL + HALTED，
    而不是放行。完全没有成交记录时返回 EMPTY_STATE + TRADING_ALLOWED，
    避免新账户被空历史卡死。
    """
    cfg = dict(DEFAULT_CB, **(cfg or {}))
    now = as_of or datetime.datetime.now()
    today = now.date()
    week_start = today - datetime.timedelta(days=today.weekday())
    month_start = today.replace(day=1)

    size, cash, mv = _account_size(s)
    evs, bad = _terminal_events(s)
    warnings = []
    rules = []

    def add(rule, threshold, observed, active_until, detail):
        rules.append({"rule": rule, "threshold": threshold, "observed": observed,
                      "active_until": active_until, "detail": detail})

    if not (s.get("trades") or []):
        return {"recommendation": "TRADING_ALLOWED", "data_quality": "EMPTY_STATE",
                "triggered_rules": [], "warnings": ["无成交记录，按空历史放行"],
                "metrics": {"theses_scanned": 0}, "config": cfg,
                "rationale": "账户尚无成交记录，熔断无输入；不阻塞新账户。"}

    if size <= 0:
        return {"recommendation": "HALTED", "data_quality": "PARTIAL",
                "triggered_rules": [{"rule": "incomplete_state_data", "threshold": None,
                                     "observed": size, "active_until": None,
                                     "detail": "账户总资产算不出来（现金+持仓市值<=0）"}],
                "warnings": ["账户总资产非正，无法计算回撤百分比"],
                "metrics": {"theses_scanned": len(evs)}, "config": cfg,
                "rationale": "数据残缺，按 fail-closed 停手，修好再跑。"}

    if bad:
        # pnl 字段是 2026-11 底才加进卖出成交的，10~11 月的旧记录普遍缺值。
        # 只有**落在评估窗口内**（本月）或**比最近一笔有效卖出还新**的缺值才会影响
        # 本次判定，按 fail-closed 停手；窗口外的历史缺值只告警，不永久卡死账户。
        last_good = evs[-1]["last_time"] if evs else ""
        in_window = [b for b in bad if (b.get("time") or "")[:10] >= month_start.isoformat()]
        newer = [b for b in bad if (b.get("time") or "") > last_good]
        blocking = in_window or newer
        if blocking:
            warnings.append("有 %d 笔卖出成交缺 pnl 且落在评估窗口内，已排除" % len(blocking))
            add("incomplete_state_data", None, len(blocking), None,
                "评估窗口内有 %d 笔卖出缺已实现盈亏，无法完整计算回撤与连亏"
                % len(blocking))
        if len(bad) > len(blocking):
            warnings.append("另有 %d 笔历史卖出缺 pnl（pnl 字段 2026-11 底才加入），"
                            "在评估窗口外，不影响本次判定" % (len(bad) - len(blocking)))

    def _sum(pred):
        return sum(e["pnl"] for e in evs if pred(e))

    pnl_today = _sum(lambda e: e["date"] == today.isoformat())
    pnl_wtd = _sum(lambda e: e["date"] >= week_start.isoformat())
    pnl_mtd = _sum(lambda e: e["date"] >= month_start.isoformat())

    streak, last_loss = 0, None
    for e in reversed(evs):
        if e["pnl"] < 0:
            # 2026-12-18：部分减仓与 <1% 微亏不计连亏（不计数，也不重置冷却起点）
            if not e["full_exit"] or abs(e["pnlPct"]) < 1.0:
                continue
            streak += 1
            if last_loss is None:
                last_loss = e
        else:
            break

    if pnl_today <= -cfg["max_daily_loss_pct"] / 100.0 * size:
        add("max_daily_loss", cfg["max_daily_loss_pct"], round(pnl_today, 2),
            _next_weekday(today).isoformat() + "T00:00:00",
            "当日已实现亏损 %.0f 元（账户 %.0f 的 %.2f%%）"
            % (pnl_today, size, abs(pnl_today) / size * 100))
    if pnl_wtd <= -cfg["weekly_drawdown_pct"] / 100.0 * size:
        nxt_mon = week_start + datetime.timedelta(days=7)
        add("weekly_drawdown", cfg["weekly_drawdown_pct"], round(pnl_wtd, 2),
            nxt_mon.isoformat() + "T00:00:00",
            "本周已实现回撤 %.0f 元（%.2f%%）" % (pnl_wtd, abs(pnl_wtd) / size * 100))
    if pnl_mtd <= -cfg["monthly_drawdown_pct"] / 100.0 * size:
        nxt_m = (month_start + datetime.timedelta(days=32)).replace(day=1)
        add("monthly_drawdown", cfg["monthly_drawdown_pct"], round(pnl_mtd, 2),
            nxt_m.isoformat() + "T00:00:00",
            "本月已实现回撤 %.0f 元（%.2f%%）" % (pnl_mtd, abs(pnl_mtd) / size * 100))
    if streak >= cfg["losing_streak_n"] and last_loss:
        try:
            lt = datetime.datetime.strptime(last_loss["last_time"], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            lt = now
        until = lt + datetime.timedelta(hours=cfg["cooldown_hours"])
        until = _cap_close_window(until, s.get("account") or "")
        add("losing_streak_cooldown", cfg["losing_streak_n"], streak,
            until.isoformat(timespec="seconds"),
            "连续 %d 个终局亏损事件，最近一次离场 %s（%s %.0f 元）"
            % (streak, last_loss["last_time"], last_loss.get("name") or last_loss["code"],
               last_loss["pnl"]))

    halted = any(r["rule"] in ("max_daily_loss", "weekly_drawdown", "monthly_drawdown",
                               "incomplete_state_data") for r in rules)
    rec = "HALTED" if halted else ("COOLDOWN" if rules else "TRADING_ALLOWED")
    dq = "PARTIAL" if any(r["rule"] == "incomplete_state_data" for r in rules) else "OK"

    if rec == "TRADING_ALLOWED":
        rationale = "已实现盈亏未触发任何熔断阈值，可正常开新仓。"
    elif rec == "COOLDOWN":
        rationale = "连亏冷却中：不开新仓，只管理现有持仓。"
    else:
        rationale = "回撤阈值已触发或账户数据残缺：停止新开仓，修好数据后重跑。"

    return {
        "recommendation": rec,
        "as_of_date": today.isoformat(),
        "triggered_rules": rules,
        "metrics": {
            "realized_pnl_today": round(pnl_today, 2),
            "realized_pnl_wtd": round(pnl_wtd, 2),
            "realized_pnl_mtd": round(pnl_mtd, 2),
            "consecutive_losses": streak,
            "last_loss_exit_at": last_loss["last_time"] if last_loss else None,
            "theses_scanned": len(evs),
            "account_size": round(size, 2),
            "cash": round(cash, 2),
            "holdings_mv": round(mv, 2),
        },
        "config": cfg,
        "data_quality": dq,
        "warnings": warnings,
        "rationale": rationale,
    }


# ---------------------------------------------------------------- 暴露上限

def _index_metrics(code):
    bars = _kline(code, 120)
    if len(bars) < 61:
        return None
    c = [b[2] for b in bars]
    last = c[-1]
    ma20 = sum(c[-20:]) / 20.0
    ma20_prev = sum(c[-25:-5]) / 20.0
    ret5 = (c[-1] / c[-6] - 1) * 100
    ret20 = (c[-1] / c[-21] - 1) * 100
    hi60 = max(c[-60:])
    dd60 = (last / hi60 - 1) * 100
    trend = 50 + _clamp((last / ma20 - 1) * 100, -10, 10) * 4
    mom = 50 + _clamp(ret20, -20, 20) * 2
    dds = 100 + _clamp(dd60, -30, 0) * 3
    return {"code": code, "date": bars[-1][0], "close": round(last, 2),
            "ma20": round(ma20, 2), "above_ma20": last > ma20,
            "ma20_rising": ma20 > ma20_prev,
            "ret5": round(ret5, 2), "ret20": round(ret20, 2), "dd60": round(dd60, 2),
            "trend_score": round(_clamp(trend, 0, 100), 1),
            "momentum_score": round(_clamp(mom, 0, 100), 1),
            "drawdown_score": round(_clamp(dds, 0, 100), 1),
            "score": round(_clamp(0.4 * trend + 0.3 * mom + 0.3 * dds, 0, 100), 1)}


def exposure_posture(indexes=None):
    """暴露上限：多维加权合成后，取 min(合成, 市场状态 cap)。

    借鉴 exposure-coach 的关键结构——**cap 优先于加权平均**：市场处于 correction 时
    直接把上限压到 20%，不让其他维度的高分把它拉回去。

    警告：权重与 cap 数值均为**未校准**的启发式，不是预测，也不改动服务端任何
    regimePosCap / maxTotalPos 参数。输出仅供评审参考。
    """
    idx = []
    for code, name in (indexes or INDEXES):
        m = _index_metrics(code)
        if m:
            m["name"] = name
            idx.append(m)
    if not idx:
        return {"error": "指数日K取不到，无法合成暴露上限"}

    composite = round(sum(m["score"] for m in idx) / len(idx))
    ceiling_composite = int(round(20 + 0.8 * composite))

    n_above = sum(1 for m in idx if m["above_ma20"])
    n_rising = sum(1 for m in idx if m["ma20_rising"])
    avg_ret20 = sum(m["ret20"] for m in idx) / len(idx)
    majority = len(idx) / 2.0

    if avg_ret20 <= -8 and n_above < majority:
        state, cap, action = "correction", 20, "REDUCE_ONLY"
        reason = "多数指数跌破 MA20 且 20 日均涨幅 %.1f%%，按 correction 压顶" % avg_ret20
    elif n_above < majority:
        state, cap, action = "under_pressure", 60, "NEW_ENTRY_ALLOWED"
        reason = "多数指数跌破 MA20，participation 转弱，cap 压到 60%"
    elif n_above >= majority and n_rising >= majority:
        state, cap, action = "confirmed_uptrend", 90, "NEW_ENTRY_ALLOWED"
        reason = "多数指数站上 MA20 且 MA20 上行，cap 放到 90%"
    else:
        state, cap, action = "neutral", ceiling_composite, "NEW_ENTRY_ALLOWED"
        reason = "指数方向分歧，不额外压顶"

    ceiling = min(ceiling_composite, cap)
    if ceiling <= 30:
        action = "CASH_PRIORITY"
    elif ceiling <= 50:
        action = "REDUCE_ONLY"

    return {
        "exposure_ceiling_pct": ceiling,
        "composite_score": composite,
        "ceiling_from_composite": ceiling_composite,
        "market_state": state,
        "cap_pct": cap,
        "cap_applied": cap < ceiling_composite,
        "recommendation": action,
        "confidence": "HIGH" if len(idx) == len(indexes or INDEXES) else "LOW",
        "component_scores": {m["name"]: m["score"] for m in idx},
        "indices": idx,
        "reason": reason,
        "calibration": "未校准启发式：权重 0.4/0.3/0.3 与 cap 20/60/90 均为模型选择，"
                       "非预测，不改动服务端 regimePosCap / maxTotalPos。",
    }


# ---------------------------------------------------------------- MAE / MFE

def _episodes(s):
    """按 code 走成交序列，切出持仓 episode（买入开、卖光平）。"""
    trades = sorted([t for t in (s.get("trades") or [])
                     if t.get("side") in ("买入", "卖出")],
                    key=lambda x: str(x.get("time") or ""))
    pos, eps = {}, []
    for t in trades:
        code = t.get("code") or ""
        qty = t.get("qty") or 0
        px = t.get("price") or 0
        tm = str(t.get("time") or "")
        if t.get("side") == "买入":
            e = pos.get(code)
            if not e:
                e = {"code": code, "name": t.get("name"), "start": tm[:10],
                     "entry_time": tm, "qty": 0, "cost": 0.0, "realized": 0.0,
                     "pnl_legs": 0, "legs": 0}
                pos[code] = e
            e["qty"] += qty
            e["cost"] += px * qty
            e["legs"] += 1
            e["entry_price"] = e["cost"] / e["qty"] if e["qty"] else px
        else:
            e = pos.get(code)
            if not e:
                continue
            # 卖出必须按持仓均价扣减成本，否则加仓后 entry_price 会被摊高、
            # MAE/MFE 全部失真（2026-12-10 首版漏了这一步，万向钱潮 13.26 被算成 24.49）。
            ep = e.get("entry_price") or px
            sold = min(qty, e["qty"]) if e["qty"] > 0 else qty
            e["cost"] -= ep * sold
            e["qty"] -= qty
            e["legs"] += 1
            pnl = t.get("pnl")
            if isinstance(pnl, (int, float)) and not isinstance(pnl, bool) and pnl == pnl:
                e["realized"] += float(pnl)
                e["pnl_legs"] += 1
            if e["qty"] <= 0:
                e["end"] = tm[:10]
                e["exit_time"] = tm
                e["closed"] = True
                eps.append(e)
                pos.pop(code, None)
    for e in pos.values():
        if e["qty"] > 0:
            e["end"] = None
            e["closed"] = False
            eps.append(e)
    return eps


def _excursion(code, start, end, entry_price):
    bars = _kline(code, 250)
    sel = [b for b in bars if b[0] >= start and (end is None or b[0] <= end)]
    if not sel or not entry_price:
        return None
    lo = min(b[4] for b in sel)
    hi = max(b[3] for b in sel)
    return {"mae": (lo / entry_price - 1) * 100, "mfe": (hi / entry_price - 1) * 100,
            "bars": len(sel), "first": sel[0][0], "last": sel[-1][0],
            "last_close": sel[-1][2]}


def mae_mfe(s, stop_pct=-6.0, take_pct=8.0):
    """每个 episode 的最大不利/最大有利偏移，用于校准止损止盈阈值松紧。

    MAE/MFE 用日 K 的最低/最高价（含盘中极值），比收盘价更接近真实承受幅度。
    """
    eps = _episodes(s)
    rows, skipped = [], 0
    for e in eps:
        ex = _excursion(e["code"], e["start"], e.get("end"), e.get("entry_price"))
        if not ex:
            skipped += 1
            continue
        rows.append({
            "code": e["code"], "name": e.get("name"), "closed": e["closed"],
            "start": e["start"], "end": e.get("end"),
            "entry_price": round(e.get("entry_price") or 0, 3),
            "realized": (round(e.get("realized") or 0, 2) if e.get("pnl_legs") else None),
            "mae": round(ex["mae"], 2), "mfe": round(ex["mfe"], 2),
            "bars": ex["bars"],
            "hit_stop": ex["mae"] <= stop_pct,
            "hit_take": ex["mfe"] >= take_pct,
            "dip_then_recover": ex["mae"] <= -2.0 and ex["mfe"] >= 2.0,
        })

    closed = [r for r in rows if r["closed"]]
    n = len(closed)

    def _pct(cnt):
        return round(cnt / n * 100, 1) if n else None

    dipped = [r for r in closed if r["mae"] <= -2.0]
    cal = {
        "episodes_total": len(rows),
        "episodes_closed": n,
        "episodes_open": len(rows) - n,
        "skipped_no_kline": skipped,
        "mae_le_stop_pct": _pct(sum(1 for r in closed if r["hit_stop"])),
        "mfe_ge_take_pct": _pct(sum(1 for r in closed if r["hit_take"])),
        "dipped_below_minus2": len(dipped),
        "dipped_then_recovered_pct": (round(sum(1 for r in dipped if r["dip_then_recover"])
                                            / len(dipped) * 100, 1) if dipped else None),
        "mean_mae": round(sum(r["mae"] for r in closed) / n, 2) if n else None,
        "mean_mfe": round(sum(r["mfe"] for r in closed) / n, 2) if n else None,
        "stop_pct_used": stop_pct,
        "take_pct_used": take_pct,
    }
    return {"episodes": rows, "calibration": cal}


# ---------------------------------------------------------------- CLI

def _print_circuit(acc, r):
    print("[%s] 熔断：%s（数据 %s）" % (acc, r["recommendation"], r["data_quality"]))
    m = r.get("metrics") or {}
    if m.get("account_size"):
        print("  账户 %.0f｜当日已实现 %+.0f｜本周 %+.0f｜本月 %+.0f｜连亏 %s 个终局事件"
              % (m["account_size"], m["realized_pnl_today"], m["realized_pnl_wtd"],
                 m["realized_pnl_mtd"], m["consecutive_losses"]))
    for x in r.get("triggered_rules") or []:
        print("  ⚠ %s：%s（至 %s）" % (x["rule"], x["detail"], x["active_until"] or "数据修好为止"))
    for w in r.get("warnings") or []:
        print("  ! %s" % w)
    print("  → %s" % r.get("rationale", ""))


def _print_exposure(r):
    if r.get("error"):
        print("暴露上限：%s" % r["error"])
        return
    print("暴露上限建议：%d%%（合成 %d%% → cap %d%%，状态 %s，%s）"
          % (r["exposure_ceiling_pct"], r["ceiling_from_composite"], r["cap_pct"],
             r["market_state"], "cap 已压顶" if r["cap_applied"] else "cap 未触发"))
    print("  建议动作：%s｜置信度 %s" % (r["recommendation"], r["confidence"]))
    for m in r["indices"]:
        print("  %s 收 %.2f｜MA20 %.2f｜%s｜20日 %+.1f%%｜60日回撤 %.1f%%｜得分 %.1f"
              % (m["name"], m["close"], m["ma20"],
                 "站上" if m["above_ma20"] else "跌破", m["ret20"], m["dd60"], m["score"]))
    print("  理由：%s" % r["reason"])
    print("  注意：%s" % r["calibration"])


def _print_maemfe(acc, r):
    c = r["calibration"]
    print("[%s] MAE/MFE：episode %d（已平 %d／未平 %d），无日K跳过 %d"
          % (acc, c["episodes_total"], c["episodes_closed"], c["episodes_open"],
             c["skipped_no_kline"]))
    if c["episodes_closed"]:
        print("  已平 episode：均值 MAE %.2f%%｜均值 MFE %.2f%%" % (c["mean_mae"], c["mean_mfe"]))
        print("  MAE 触及止损线(%.0f%%) 的比例：%s%%｜MFE 触及止盈线(%.0f%%) 的比例：%s%%"
              % (c["stop_pct_used"], c["mae_le_stop_pct"],
                 c["take_pct_used"], c["mfe_ge_take_pct"]))
        if c["dipped_below_minus2"]:
            print("  R23 校准：浮亏跌破 -2%% 的 %d 个 episode 中，%s%% 之后又涨回 +2%% 以上"
                  "（这部分按 R23 减半会砍错）"
                  % (c["dipped_below_minus2"], c["dipped_then_recovered_pct"]))
    worst = sorted(r["episodes"], key=lambda x: x["mae"])[:5]
    if worst:
        print("  MAE 最深 5 个：")
        for x in worst:
            print("    %s %s｜%s→%s｜入场 %.2f｜MAE %.2f%%｜MFE %.2f%%｜已实现 %s"
                  % (x["code"], x["name"], x["start"], x["end"] or "持仓中",
                     x["entry_price"], x["mae"], x["mfe"],
                     ("%+.0f" % x["realized"]) if x["realized"] is not None else "无pnl记录"))


def main():
    ap = argparse.ArgumentParser(description="账户级风控只读模块")
    ap.add_argument("cmd", choices=["circuit", "exposure", "maemfe", "all"])
    ap.add_argument("--accounts", default=",".join(ACCOUNTS))
    ap.add_argument("--max-daily-loss-pct", type=float)
    ap.add_argument("--losing-streak-n", type=int)
    ap.add_argument("--cooldown-hours", type=float)
    ap.add_argument("--weekly-drawdown-pct", type=float)
    ap.add_argument("--monthly-drawdown-pct", type=float)
    ap.add_argument("--stop-pct", type=float, default=-6.0)
    ap.add_argument("--take-pct", type=float, default=8.0)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    cfg = {k: v for k, v in [
        ("max_daily_loss_pct", a.max_daily_loss_pct),
        ("losing_streak_n", a.losing_streak_n),
        ("cooldown_hours", a.cooldown_hours),
        ("weekly_drawdown_pct", a.weekly_drawdown_pct),
        ("monthly_drawdown_pct", a.monthly_drawdown_pct)] if v is not None}

    accs = [x.strip() for x in a.accounts.split(",") if x.strip()]
    out = {}
    if a.cmd in ("circuit", "maemfe", "all"):
        for acc in accs:
            s = _state(acc)
            if not s:
                print("[%s] 取数失败" % acc)
                continue
            if a.cmd in ("circuit", "all"):
                out.setdefault(acc, {})["circuit"] = circuit_breaker(s, cfg)
            if a.cmd in ("maemfe", "all"):
                out.setdefault(acc, {})["maemfe"] = mae_mfe(s, a.stop_pct, a.take_pct)
    if a.cmd in ("exposure", "all"):
        out["exposure"] = exposure_posture()

    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return
    for acc in accs:
        d = out.get(acc) or {}
        if "circuit" in d:
            _print_circuit(acc, d["circuit"])
        if "maemfe" in d:
            _print_maemfe(acc, d["maemfe"])
    if "exposure" in out:
        _print_exposure(out["exposure"])


if __name__ == "__main__":
    main()
