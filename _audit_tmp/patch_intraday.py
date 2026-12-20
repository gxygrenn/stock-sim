# -*- coding: utf-8 -*-
import io

p = "_intraday.py"
s = io.open(p, encoding="utf-8").read()
start = s.index("def _tech(code):")
end = s.index("def _buy_cap(s):")
new = r'''def _tech(code):
    """R1/R24/R40 需要的客观量：量比、均线排列、20 日新高、RPS 相对强度。

    2026-12-10 新增；2026-12-20 对齐服务端 sim_signals.tech_score 口径（规则预检依赖）：
      · 多头排列 = MA5 > MA20 > MA60（旧版误用 MA5>MA10>MA20）
      · 20日新高 = 现价 >= 近 20 日最高价（high，旧版用收盘）
      · 放量上涨 = 量比 > 2 且当日 pct >= 0；阳线突破 = 20日新高 且 pct >= 0
      · 相对强度高 = 20日涨幅 > 15% 且 60日涨幅 > 5%
    日K 结构 = (date, open, close, high, low, vol)，取自本地 multi-market/server.py。
    2026-12-18：us 用腾讯实时行情算量比与现价口径（日K 末根落后一场），A股保持日K口径。
    返回 dict 或 None。字段：ret20/pct/volRatio/ma5/ma20/ma60/bull/newHigh20/volUp/yangBreak/
    rsStrong/comps/dd20/last/date/stale。
    """
    if code in _TECH_CACHE:
        return _TECH_CACHE[code]
    global _SERVER
    val = None

    def _derive(closes, highs, vols, pct, date, stale):
        n = len(closes)
        ma = lambda k: sum(closes[-k:]) / k
        ma5, ma20 = ma(5), ma(20)
        ma60 = ma(60) if n >= 60 else ma20
        prev5 = vols[-6:-1]
        avg5 = (sum(prev5) / len(prev5)) if prev5 else 0
        vr = (vols[-1] / avg5) if avg5 else None
        high20 = max(highs[-20:]) if highs else closes[-1]
        nh = closes[-1] >= high20
        r20 = (closes[-1] / closes[-21] - 1) * 100 if n > 21 else 0.0
        r60 = (closes[-1] / closes[-61] - 1) * 100 if n > 61 else 0.0
        bull = ma5 > ma20 > ma60
        vol_up = bool(vr and vr > 2.0 and pct >= 0)
        yang = bool(nh and pct >= 0)
        rs = bool(r20 > 15 and r60 > 5)
        comps = [k for k, ok in (("多头排列", bull), ("相对强度高", rs), ("20日新高", nh),
                                 ("放量上涨", vol_up), ("阳线突破", yang)) if ok]
        return {"ret20": r20, "pct": pct, "volRatio": vr, "ma5": ma5, "ma20": ma20, "ma60": ma60,
                "bull": bull, "newHigh20": nh, "volUp": vol_up, "yangBreak": yang,
                "rsStrong": rs, "comps": comps, "dd20": (closes[-1] / high20 - 1) * 100,
                "last": closes[-1], "date": date, "stale": stale}

    try:
        if _SERVER is None:
            import os
            sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "multi-market"))
            import server as _srv
            _SERVER = _srv
        bars = _SERVER.fetch_kline(code, 80)
        if len(bars) >= 22:
            c = [b[2] for b in bars]
            hi = [b[3] for b in bars]
            v = [b[5] for b in bars]
            today = datetime.date.today().strftime("%Y-%m-%d")
            pct = (c[-1] / c[-2] - 1) * 100 if c[-2] else 0.0
            val = _derive(c, hi, v, pct, bars[-1][0], bars[-1][0] != today)
            if code.startswith("us"):
                q = _live_quote(code)
                if q and q.get("ts") and q["price"] > 0 and q["vol"] > 0:
                    qd = q["ts"][:10]
                    et = _et_now()
                    hm = et.hour * 60 + et.minute
                    today_et = et.strftime("%Y-%m-%d")
                    if qd == today_et:
                        frac = max((hm - 570) / 390.0, 0.05) if 570 <= hm < 960 else 1.0
                    elif hm < 570:
                        frac = 1.0
                    else:
                        frac = None
                    prior_b = [b for b in bars if b[0] < qd]
                    prior = [b[5] for b in prior_b][-5:]
                    if frac and len(prior) == 5 and sum(prior) > 0:
                        closes = [b[2] for b in prior_b] + [q["price"]]
                        highs = [b[3] for b in prior_b] + [q["price"]]
                        if len(closes) >= 21:
                            vols = [b[5] for b in prior_b] + [q["vol"] / frac]
                            val.update(_derive(closes, highs, vols, q["pct"], qd,
                                               not (qd == today_et or hm < 570)))
    except Exception:
        val = None
    _TECH_CACHE[code] = val
    return val


def _precheck(p, s, cap, tech, hold, idx_pct=None, cb=None, total=0.0):
    """规则预检（2026-12-20 新增，借鉴「把可计算的从 prompt 搬到代码」）。

    用摘要实测值 + state.config 把确定性可算的 R 规则直接算出来，返回 (line, triggers)。
    评审必须以此为准：triggers 里列出的规则按对应 R 原文处理；这里不改任何门槛。只读纯函数。
    """
    cfg = s.get("config") or {}
    delta = float(p.get("delta") or 0)
    reason = str(p.get("reason") or "")
    is_buy = (p.get("direction") or "") == "买入"
    code = (p.get("code") or "").lower()
    h = hold.get(code)
    t = tech or {}
    pct, vr, r20 = t.get("pct"), t.get("volRatio"), t.get("ret20")
    vol_s = ("%.2f" % vr) if vr is not None else "-"
    vtag = "?" if (t.get("stale") or vr is None) else ""
    comps = t.get("comps") or []
    slope = float(cfg.get("stopLossPct") or -6)
    tp = float(cfg.get("takeProfitPct") or 8)
    trail = float(cfg.get("trailPct") or 5)
    parts, trig = [], []
    if cb and str(cb.get("recommendation") or "").upper() in ("HALTED", "COOLDOWN"):
        until = ""
        for r in cb.get("triggered_rules") or []:
            if r.get("active_until"):
                until = str(r.get("active_until"))[:10]
                break
        parts.append("R39熔断禁买(%s%s)" % (cb.get("recommendation"), (" 至" + until) if until else ""))
        trig.append("R39")
    if is_buy:
        if h and h.get("cost"):
            cum0 = ((h.get("price") or 0) / h["cost"] - 1) * 100
            parts.append("已持仓 累%+.2f%%" % cum0)
        if t:
            n = len(comps)
            if delta >= 2.5:
                r1 = "达标" if n >= 2 else "未达"
            elif delta >= 2.0:
                r1 = "等效达标" if n >= 2 else "未达"
            else:
                r1 = "转复核" if n >= 3 else "未达"
            parts.append("R1%s[%s %d/5]" % (r1, "+".join(comps) if comps else "无", n))
            if r1 == "未达":
                trig.append("R1")
        else:
            parts.append("R1无日K(按delta)")
        if idx_pct is not None and idx_pct <= -3.0:
            if pct is not None and pct > 0:
                parts.append("R12豁免(逆势%+.1f%%)" % pct)
            elif len(comps) >= 4:
                parts.append("R12豁免(分量%d/5)" % len(comps))
            else:
                parts.append("R12触发(指数%+.1f%% 门槛+0.5)" % idx_pct)
                trig.append("R12")
        if pct is not None:
            if pct <= -7.0:
                parts.append("R19触发(跌停不追 日%.1f%%)" % pct)
                trig.append("R19")
            elif pct <= -3.0 and (vr is None or vr < 1.0):
                parts.append("R19触发(缩量回踩 日%.1f%% 量比%s%s 门槛+0.5)" % (pct, vol_s, vtag))
                trig.append("R19")
            elif pct <= -3.0:
                parts.append("R19回踩放量(日%.1f%% 量比%s)" % (pct, vol_s))
        if r20 is not None:
            if r20 > 25.0:
                parts.append("R41触发(20日%+.0f%%>25%% 双豁免失效)" % r20)
                trig.append("R41")
            elif r20 >= 16.0:
                dual = (pct is not None and 2.0 <= pct < 5.0 and vr is not None and vr >= 1.2)
                if dual:
                    parts.append("R24豁免(20日%+.0f%% 日%+.1f%% 量比%s)" % (r20, pct, vol_s))
                else:
                    parts.append("R24触发(20日%+.0f%% 日%s 量比%s%s)" % (
                        r20, ("%+.1f%%" % pct) if pct is not None else "-", vol_s, vtag))
                    trig.append("R24")
            else:
                parts.append("R24未触发(20日%+.0f%%)" % r20)
        if reason.startswith("快讯"):
            n = len(comps)
            if not (n >= 3 and delta >= 3.0):
                parts.append("R38触发(快讯驱动 分量%d δ%.1f 需≥3/3.0)" % (n, delta))
                trig.append("R38")
            else:
                parts.append("R38过(快讯驱动 分量%d δ%.1f)" % (n, delta))
        if h and h.get("cost"):
            px = t.get("last") or h.get("price") or 0
            cost = h["cost"]
            cum = (px / cost - 1) * 100 if cost else 0
            if px and px < cost:
                parts.append("R35触发(现价%.2f<均价%.2f 累%+.1f%%)" % (px, cost, cum))
                trig.append("R35")
            peak = h.get("peak") or px
            dd = (px / peak - 1) * 100 if peak else 0
            if cum >= tp:
                parts.append("R10触发(累%+.1f%%≥止盈%.0f%%)" % (cum, tp))
                trig.append("R10")
            elif cum > 0 and dd <= -trail:
                parts.append("R10触发(峰值回撤%+.1f%% 累%+.1f%%)" % (dd, cum))
                trig.append("R10")
            elif cum >= tp - 2:
                parts.append("R11临界(累%+.1f%% 距止盈%.1fpp 不批加仓)" % (cum, tp - cum))
                trig.append("R11")
        if cap:
            if not cap.get("ok"):
                parts.append("R21可下%.0f<minBuy%s" % (cap["cap"], cap["minBuy"]))
            else:
                parts.append("R21可下%.0f" % cap["cap"])
            if cap.get("maxHold") and cap.get("nHold", 0) >= cap["maxHold"] and not h:
                parts.append("席位%d/%d满(仅置换)" % (cap["nHold"], cap["maxHold"]))
    else:
        px = t.get("last") or (h.get("price") if h else 0) or 0
        cum = ((px / h["cost"] - 1) * 100) if (h and h.get("cost")) else 0.0
        parts.append("持仓 累%+.2f%% 日%s" % (cum, ("%+.1f%%" % pct) if pct is not None else "-"))
        if h and h.get("cost") and cum <= slope:
            parts.append("R8触发(已破止损%.0f%%)" % slope)
            trig.append("R8")
        elif h and h.get("cost"):
            parts.append("R36:浮亏未达止损线(%.0f%%)按R22" % slope)
        if t:
            peak = h.get("peak") if h else None
            if cum >= tp:
                parts.append("R10触发(累%+.1f%%≥止盈%.0f%%)" % (cum, tp))
                trig.append("R10")
            elif peak and cum > 0 and (px / peak - 1) * 100 <= -trail:
                parts.append("R10触发(峰值回撤%+.1f%%)" % ((px / peak - 1) * 100))
                trig.append("R10")
        if p.get("zombie"):
            w = ((h.get("price") or 0) * (h.get("shares") or 0) / total * 100) if (h and total) else 0.0
            parts.append("R31满席腾位(权重%.1f%%)" % w)
        if reason.startswith("快讯"):
            weak = ((not t.get("bull")) and delta < 2.0) or (pct is not None and pct <= -3.0)
            if not weak:
                parts.append("R37触发(快讯未获技术确认)")
                trig.append("R37")
            else:
                parts.append("R37技术确认过")
    return "｜".join(parts), trig


'''
s = s[:start] + new + s[end:]
io.open(p, "w", encoding="utf-8").write(s)
print("patched", len(new))
