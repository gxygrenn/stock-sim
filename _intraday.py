#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""盘中引擎一次到位：refresh + scan + 待审清单 压缩输出，或批量写回评审结论。

为什么要有它：
  原先每轮要对 3 个账户分别 refresh → scan → GET state，9 次工具调用，
  而 state 原始 JSON 有 330KB，稍微打印多一点就吃掉几万 token。
  这里把整轮压成 1 次调用 + 约 3KB 的摘要输出。

用法:
  python _intraday.py --cycle                      # 三账户全跑
  python _intraday.py --cycle --accounts us        # 只跑美股
  python _intraday.py --cycle --accounts cn_conservative,cn_aggressive
  python _intraday.py --review _reviews.json       # 批量写回评审结论
  python _intraday.py --cycle --dry-run            # 只看不写（不调 refresh/scan）

2026-12-20：每条 waiting 下方多印一行「└ 预检」——由代码按摘要实测值 + state.config 预先算好
R1 六分量（对齐 sim_signals.tech_score 口径）/R12/R19/R24/R38/R39/R41/R35/R11/R10/R21 的触发与否，
评审直接照预检裁决（⛔ 标出已触发规则）；`--review` 每次提交追加 `_review_submitted.jsonl`
供 `_shadow_reconcile.py` 对比「提交 verdict vs 落库 reviewLog」。

2026-12-20（第二批，借鉴 Vibe-Trading live/enforcement + desk/grounding + governance/ledger）：
  `--review` 先过确定性硬闸门 `_buy_gate`（R39/R35/R41/R24/R19/R38 + 预算/限买，命中本地拒收不发送），
  再过 note 数值落地校验 `_note_grounding`（只告警）；POST 前写 `_review_pending.json`，
  失败/超时回读 reviewLog 判定已落库/未落库、不自动重发；提交留痕走 `_audit_chain` 哈希链。
  `--cycle`/`--review`/`--flush` 写 `snap/heartbeat.json`，`--health` 查心跳与 approved 挂起。

_reviews.json 格式（2026-12-08 起结构化；服务端有落库前护栏，缺字段会被拒收）:
  [{"account":"us","code":"usPLTR","verdict":"HOLD","confidence":60,"note":"..."},
   {"account":"cn_aggressive","code":"sz000002","verdict":"SELL","confidence":72,
    "action":"reduce","qtyMode":"half","ruleSet":"R-set-v34",
    "metrics":{"delta":1.2,"r1":["多头排列"],"r1Count":1,"volRatio":0.8,"ret20":-3.1,"pct":-1.2},
    "note":"R23 提前减半…【R23减半:累-3.1%/日-1.2%/delta1.2/分量1】"}]

  字段约定：
    candidateId  从同一轮 waiting 清单复制，禁止按股票代码补填；缺 ID 的历史服务仍支持旧协议
    action      八态 buy/add/hold/watch/reduce/sell/avoid/alert（缺省按 verdict 推导）
    ruleSet     评审规则集版本，固定填 "R-set-v34"（改 R 口径必须升版）
    2026-12-22 起 R44（数据降级禁买：日K缺失/滞后或量比/ATR 不可得）、
    R45（ATR14% >5% 高波动禁买）在本地硬闸门与预检行生效（R-set-v32→v33）。
    metrics     delta 必填（执行类）；r1 只能填六项封闭清单里的分量名
    qtyMode     卖出/减仓必填 half/partial/clear（half=只卖一半，不腾席位）
    weightBase  note 里出现仓位/权重百分比时必填（写清分母口径，R30）
    rebuy       回买/回补类必填 {sellPrice, price}（R32 同屏留证）
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.request

from _file_lock import locked

BASE = "https://stock-sim-us.app.workbuddy.host"
SHARECODE = "6R7GBTHXQI"  # 2026-11-12 平台改版：所有请求必须带 sharecode，否则网关 403


def _url(path):
    # 本地联调只能指向环回地址，线上分享凭据绝不附到本地请求。
    local_port = os.environ.get("SIM_LOCAL_PORT")
    if local_port is not None:
        port = int(local_port)
        if not 1 <= port <= 65535:
            raise ValueError("SIM_LOCAL_PORT must be between 1 and 65535")
        return "http://127.0.0.1:%d%s" % (port, path)
    return BASE + path + ("&" if "?" in path else "?") + "sharecode=" + SHARECODE


ALL = ["us", "cn_conservative", "cn_aggressive"]
LABEL = {"us": "美股", "cn_conservative": "A股稳健", "cn_aggressive": "A股激进"}

# ---- 买入侧「涨幅透支」判定辅助（2026-11-23 起，配合 R24）----
# 评审层原先只看得到 delta，看不到「近 20 日已经涨了多少、当日涨跌多少」，
# 而这两个变量是买入端最有效的风险前兆（60 笔复盘：前20日≥12% 且当日≤+1% 的 11 笔全部亏损）。
# 这里只做只读取数，不改任何交易参数，也不写回任何数据。
_TREND_CACHE = {}
_SERVER = None


def _trend(code):
    """返回 (20日涨幅%, 当日涨幅%)；取不到返回 None。日K 结构=(date,open,close,high,low,vol)。"""
    if code in _TREND_CACHE:
        return _TREND_CACHE[code]
    global _SERVER
    try:
        if _SERVER is None:
            import os
            sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "multi-market"))
            import server as _srv
            _SERVER = _srv
        bars = _SERVER.fetch_kline(code, 30)
        if len(bars) < 22:
            val = None
        else:
            _BARS_DATES_CACHE[code] = sorted({str(b[0])[:10] for b in bars if b and b[0]})
            c = [b[2] for b in bars]
            val = ((c[-1] / c[-21] - 1) * 100, (c[-1] / c[-2] - 1) * 100)
    except Exception:
        val = None
    _TREND_CACHE[code] = val
    return val


_TECH_CACHE = {}
_QUOTE_CACHE = {}


def _et_now():
    """美东当前时间（ETF 冬令时 UTC-5 兜底）。"""
    try:
        from zoneinfo import ZoneInfo
        return datetime.datetime.now(ZoneInfo("America/New_York"))
    except Exception:
        return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) - datetime.timedelta(hours=5)


def _live_quote(code):
    """腾讯实时行情（只读，用于美股盘中量比/现价）。返回 dict 或 None。"""
    if code in _QUOTE_CACHE:
        return _QUOTE_CACHE[code]
    val = None
    try:
        req = urllib.request.Request("https://qt.gtimg.cn/q=" + code,
                                     headers={"User-Agent": "Mozilla/5.0"})
        txt = urllib.request.urlopen(req, timeout=8).read().decode("gbk", "ignore")
        m = re.search(r'v_\w+="([^"]*)"', txt)
        if m and m.group(1):
            p = m.group(1).split("~")
            if len(p) > 37 and p[3]:
                val = {"price": float(p[3]), "pre": float(p[4] or 0),
                       "pct": float(p[32] or 0), "vol": float(p[36] or 0),
                       "ts": p[30] or ""}
    except Exception:
        val = None
    _QUOTE_CACHE[code] = val
    return val


def _earnings_news(p, news):
    """候选近期命中的业绩/财报类快讯标题（供 R40/R5 触发留证）。无则 None。"""
    name = (p.get("name") or "").strip()
    if not name:
        return None
    kw = ("财报", "业绩", "营收", "指引", "超预期", "预增", "扭亏", "利润")
    for n in news or []:
        hits = n.get("hits") or []
        if not any(name in str(h) or str(h) in name for h in hits):
            continue
        age = hours_since(n.get("time"))
        if age < 0 or age > 24:
            continue
        txt = (n.get("title") or "") + " " + (n.get("text") or "")
        if any(k in txt for k in kw):
            return (n.get("title") or "")[:14]
    return None


def _atr14(bars):
    """Wilder ATR14 绝对值（日K 结构 (date,open,close,high,low,vol)，high=[3] low=[4]）。不足 15 根返回 None。"""
    if len(bars) < 15:
        return None
    trs = []
    for k in range(1, len(bars)):
        h, l, pc = bars[k][3], bars[k][4], bars[k - 1][2]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    atr = sum(trs[:14]) / 14.0
    for tr in trs[14:]:
        atr = (atr * 13 + tr) / 14.0
    return atr


def _last_review(s, code):
    """上次评审的结构化记忆（2026-12-22，借鉴 DSA analysis_memory_prompt：只回放结构化字段，
    不回放上一轮 note 原文，避免锚定）。返回 dict 或 None。"""
    c = (code or "").lower()
    for r in reversed(s.get("reviewLog") or []):
        if (r.get("code") or "").lower() != c:
            continue
        m = r.get("metrics") or {}
        return {"verdict": r.get("verdict"), "action": r.get("action"),
                "at": r.get("reviewedAt"), "price": r.get("priceAtReview") or r.get("fillPrice"),
                "delta": m.get("delta"), "qty": r.get("qtyMode")}
    return None


def _brief_review(r):
    if not r:
        return ""
    head = str(r.get("verdict") or "-")
    if r.get("price"):
        head += "@%.2f" % float(r["price"])
    tail = []
    if r.get("delta") is not None:
        tail.append("δ%.1f" % float(r["delta"]))
    if r.get("qty"):
        tail.append(str(r["qty"]))
    return "[%s]" % " ".join([head] + tail)


def _tech(code):
    """R1/R24/R45 需要的客观量：量比、均线排列、20 日新高、RPS 相对强度、ATR14%。

    2026-12-10 新增；2026-12-20 对齐服务端 sim_signals.tech_score 口径（规则预检依赖）：
      · 多头排列 = MA5 > MA20 > MA60（旧版误用 MA5>MA10>MA20）
      · 20日新高 = 现价 >= 近 20 日最高价（high，旧版用收盘）
      · 放量上涨 = 量比 > 2 且当日 pct >= 0；阳线突破 = 20日新高 且 pct >= 0
      · 相对强度高 = 20日涨幅 > 15% 且 60日涨幅 > 5%
    2026-12-22：新增 base（20日涨幅基期日）与 atrPct（ATR14/现价%，R45 高波动闸门；
    剔除当前 bar 的 Wilder 口径与 DSA quant_factors 一致风格）；基期日随当日 bar 入表会前移，
    摘要与 note 必须写明基期。
    日K 结构 = (date, open, close, high, low, vol)，取自本地 multi-market/server.py。
    2026-12-18：us 用腾讯实时行情算量比与现价口径（日K 末根落后一场），A股保持日K口径。
    返回 dict 或 None。字段：ret20/pct/volRatio/ma5/ma20/ma60/bull/newHigh20/volUp/yangBreak/
    rsStrong/comps/dd20/last/date/base/atrPct/stale。
    """
    if code in _TECH_CACHE:
        return _TECH_CACHE[code]
    global _SERVER
    val = None

    def _derive(closes, highs, vols, pct, date, stale, base=None, atr_abs=None):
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
        atr_pct = (atr_abs / closes[-1] * 100) if (atr_abs and closes[-1] > 0) else None
        return {"ret20": r20, "pct": pct, "volRatio": vr, "ma5": ma5, "ma20": ma20, "ma60": ma60,
                "bull": bull, "newHigh20": nh, "volUp": vol_up, "yangBreak": yang,
                "rsStrong": rs, "comps": comps, "dd20": (closes[-1] / high20 - 1) * 100,
                "last": closes[-1], "date": date, "base": base, "atrPct": atr_pct, "stale": stale}

    try:
        if _SERVER is None:
            import os
            sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "multi-market"))
            import server as _srv
            _SERVER = _srv
        bars = _SERVER.fetch_kline(code, 80)
        _BARS_DATES_CACHE[code] = sorted({str(b[0])[:10] for b in bars if b and b[0]})
        if len(bars) >= 22:
            c = [b[2] for b in bars]
            hi = [b[3] for b in bars]
            v = [b[5] for b in bars]
            today = datetime.date.today().strftime("%Y-%m-%d")
            pct = (c[-1] / c[-2] - 1) * 100 if c[-2] else 0.0
            atr_abs = _atr14(bars)
            val = _derive(c, hi, v, pct, bars[-1][0], bars[-1][0] != today,
                          bars[-21][0], atr_abs)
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
                            base_live = prior_b[-20][0] if len(prior_b) >= 20 else None
                            val.update(_derive(closes, highs, vols, q["pct"], qd,
                                               not (qd == today_et or hm < 570),
                                               base_live, atr_abs))
    except Exception:
        val = None
    _TECH_CACHE[code] = val
    return val


_BARS_DATES_CACHE = {}


def _bar_dates(code):
    """近 35 根日K的交易日期列表（升序 'YYYY-MM-DD'），用于按交易日计回补间隔。"""
    code = (code or "").lower()
    if code in _BARS_DATES_CACHE:
        return _BARS_DATES_CACHE[code]
    out = []
    try:
        global _SERVER
        if _SERVER is None:
            sys.path.insert(0, os.path.join(ROOT_DIR, "multi-market"))
            import server as _srv
            _SERVER = _srv
        bars = _SERVER.fetch_kline(code, 35)
        out = sorted({str(b[0])[:10] for b in (bars or []) if b and b[0]})
    except Exception:
        out = []
    _BARS_DATES_CACHE[code] = out
    return out


ROOT_DIR = os.path.dirname(os.path.abspath(__file__))


def _to_session_date(ts, is_us):
    """成交时间（北京时间字符串）→ 所属交易场次日期（美股按美东日期，A股按北京日期）。"""
    if not ts:
        return ""
    ts = str(ts)[:19]
    if not is_us:
        return ts[:10]
    try:
        from zoneinfo import ZoneInfo
        dt = datetime.datetime.strptime(ts, "%Y-%m-%d %H:%M:%S")
        dt = dt.replace(tzinfo=ZoneInfo("Asia/Shanghai"))
        return dt.astimezone(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")
    except Exception:
        try:
            return (datetime.datetime.strptime(ts[:16], "%Y-%m-%d %H:%M")
                    - datetime.timedelta(hours=13)).strftime("%Y-%m-%d")
        except Exception:
            return ts[:10]


def _trade_days_between(d0, d1, dates):
    """d0（不含）到 d1（含）之间的交易日数；日K日期缺失时用工作日近似。"""
    if not d0 or not d1 or d0 >= d1:
        return 0
    if dates:
        return sum(1 for d in dates if d0 < d <= d1)
    n, cur, end = 0, datetime.datetime.strptime(d0, "%Y-%m-%d").date(), datetime.datetime.strptime(d1, "%Y-%m-%d").date()
    while cur < end:
        cur += datetime.timedelta(days=1)
        if cur.weekday() < 5:
            n += 1
    return n


def _rebuy_info(code, s, price):
    """近 5 / 20 个交易日卖出留证（只读，不改门槛）。

    返回 dict：
      same: (prem%, sell_px, sell_time) 或 None —— 同一交易场次卖出（R17/R32）
      r20:  (prem%, n_td, sell_px, sell_time) 或 None —— 近 5 个交易日最近一笔卖出（R20）
      r25:  (prem%, n_td, sell_px, sell_time) 或 None —— 第 6~20 交易日最近一笔亏损/止损卖出（R25）
      line: 供摘要直接打印的一行文本
    """
    code_l = (code or "").lower()
    is_us = code_l.startswith("us")
    cur_sess = _et_now().strftime("%Y-%m-%d") if is_us else datetime.datetime.now().strftime("%Y-%m-%d")
    dates = _bar_dates(code_l)
    sells = [t for t in (s.get("trades") or [])
             if (t.get("code") or "").lower() == code_l
             and str(t.get("side") or t.get("direction") or "") == "卖出"
             and (t.get("price") or 0) > 0 and t.get("time")]
    sells.sort(key=lambda t: str(t.get("time")), reverse=True)
    px = float(price or 0)
    info = {"same": None, "r20": None, "r25": None, "line": ""}
    parts = []
    for t in sells:
        sd = _to_session_date(t.get("time"), is_us)
        ntd = _trade_days_between(sd, cur_sess, dates)
        sp = float(t["price"])
        prem = (px / sp - 1) * 100.0 if px > 0 else None
        if ntd == 0:
            if info["same"] is None and prem is not None:
                info["same"] = (prem, sp, str(t["time"]))
                parts.append("同场卖出%s@%s 溢价%+.2f%%" % (str(t["time"])[5:16], _fmt_p(sp), prem))
            continue
        if ntd <= 5 and info["r20"] is None and prem is not None:
            info["r20"] = (prem, ntd, sp, str(t["time"]))
            tag = "⛔>1%" if prem > 1.0 else "≤1%"
            parts.append("近%d交易日卖价%s@%s 溢价%+.2f%%%s" % (ntd, str(t["time"])[5:16], _fmt_p(sp), prem, tag))
        if 6 <= ntd <= 20 and info["r25"] is None and prem is not None:
            loss_sell = ((t.get("pnl") is not None and t.get("pnl") < 0)
                         or (t.get("pnlPct") is not None and t.get("pnlPct") < 0)
                         or ("止损" in str(t.get("reason") or "")))
            if loss_sell:
                info["r25"] = (prem, ntd, sp, str(t["time"]))
                tag = "⛔≥10%" if prem >= 10.0 else "<10%"
                parts.append("止损/亏卖隔%d交易日@%s 溢价%+.2f%%%s" % (ntd, _fmt_p(sp), prem, tag))
    if not parts:
        info["line"] = "近20交易日无本账户卖出记录"
    else:
        info["line"] = "｜".join(parts)
    return info


def _fmt_p(v):
    try:
        return ("%.3f" % float(v)).rstrip("0").rstrip(".")
    except Exception:
        return str(v)


def _r39_status(cb):
    """返回 (active: bool, until_str: 'YYYY-MM-DD HH:MM:SS', until_dt: datetime|None)。"""
    if not cb or str(cb.get("recommendation") or "").upper() not in ("HALTED", "COOLDOWN"):
        return False, "", None
    until = ""
    for r in cb.get("triggered_rules") or []:
        if r.get("active_until"):
            until = str(r["active_until"])[:19].replace("T", " ")
            break
    udt = None
    active = True
    if until:
        try:
            udt = datetime.datetime.strptime(until, "%Y-%m-%d %H:%M:%S")
            active = datetime.datetime.now() < udt
        except Exception:
            active = True
    return active, until, udt


def _is_strong_buy(p, tech):
    """强候选口径（2026-12-23 复盘拍板）：BUY 方向且 δ≥5.0 或 R1 强势分量≥4（R44 数据降级除外）。"""
    if (p.get("direction") or "") != "买入":
        return False
    t = tech or {}
    d = abs(float(p.get("delta") or 0))
    ncomp = len(t.get("comps") or [])
    return d >= 5.0 or ncomp >= 4


def _cur_px(code, tech, hold_map=None):
    t = tech or {}
    px = t.get("last") or 0
    if code.lower().startswith("us"):
        q = _live_quote(code)
        if q and q.get("price"):
            px = q["price"]
    if not px and hold_map:
        h = hold_map.get((code or "").lower())
        px = (h or {}).get("price") or 0
    return px


R39_PROTECT_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_r39_protect.json")


def _protect_load():
    try:
        d = json.load(open(R39_PROTECT_FILE, encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _protect_save(d):
    try:
        with locked(R39_PROTECT_FILE, wait=30, who="_intraday.r39"):
            json.dump(d, open(R39_PROTECT_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    except Exception:
        try:
            json.dump(d, open(R39_PROTECT_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except Exception:
            pass


def _protect_put(acc, p, tech, price, until, note=""):
    key = "%s:%s" % (acc, (p.get("code") or "").lower())
    d = _protect_load()
    old = d.get(key) or {}
    row = dict(old)
    row.update({
        "account": acc, "code": (p.get("code") or "").lower(), "name": p.get("name"),
        "delta": p.get("delta"), "nComp": len((tech or {}).get("comps") or []),
        "queuedAt": p.get("queuedAt"), "candidateId": p.get("candidateId"),
        "unfreezeAt": until, "lastPrice": price, "lastNote": (note or old.get("lastNote") or "")[:120],
    })
    if not old:
        row["firstProtectedAt"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        row["protectPrice"] = price
    row["lastSeenAt"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    d[key] = row
    # 清理 7 天前的陈旧记录
    cutoff = (datetime.datetime.now() - datetime.timedelta(days=7)).strftime("%Y-%m-%d")
    for k in list(d.keys()):
        if str(d[k].get("firstProtectedAt") or "")[:10] < cutoff:
            d.pop(k, None)
    _protect_save(d)
    return row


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
                until = str(r.get("active_until"))[:19].replace("T", " ")
                break
        active = True
        if until:
            try:
                active = datetime.datetime.now() < datetime.datetime.strptime(until, "%Y-%m-%d %H:%M:%S")
            except Exception:
                active = True
        if active:                     # R39 只在「当前时间早于截止时间」时生效
            parts.append("R39熔断禁买(%s%s)" % (cb.get("recommendation"), (" 至" + until[:10]) if until else ""))
            trig.append("R39")
    if is_buy:
        if h and h.get("cost"):
            cum0 = ((h.get("price") or 0) / h["cost"] - 1) * 100
            parts.append("已持仓 累%+.2f%%" % cum0)
        if t:
            n = len(comps)
            miss = [k for k in ("pct", "ret20", "volRatio", "atrPct") if t.get(k) is None]
            if t.get("stale") or miss:
                parts.append("R44数据降级禁买(%s)" % (
                    "日K滞后或量比/ATR不可得" if t.get("stale") else "缺" + "/".join(miss)))
                trig.append("R44")
            else:
                if t.get("atrPct") is not None and t["atrPct"] > 5.0:
                    parts.append("R45高波动禁买(ATR14=%.1f%%>5%%)" % t["atrPct"])
                    trig.append("R45")
                else:
                    parts.append("ATR%.1f%%" % t["atrPct"])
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
            parts.append("R1无日K(按delta)｜R44数据降级禁买(无日K)")
            trig.append("R44")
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
            if r20 > 35.0:
                parts.append("R41触发(20日%+.0f%%>35%% 双豁免失效)" % r20)
                trig.append("R41")
            elif r20 >= 25.0:
                dual = (pct is not None and 2.0 <= pct < 5.0 and vr is not None and vr >= 1.2)
                if dual:
                    parts.append("R24豁免(20日%+.0f%% 日%+.1f%% 量比%s)" % (r20, pct, vol_s))
                else:
                    parts.append("R24触发(20日%+.0f%% 日%s 量比%s%s)" % (
                        r20, ("%+.1f%%" % pct) if pct is not None else "-", vol_s, vtag))
                    trig.append("R24")
            else:
                parts.append("R24未触发(20日%+.0f%%)" % r20)
        # R20 / R25 / R32 跨日或同日回补（2026-12-23 补入预检，门槛与原 prompt 完全一致）
        try:
            _rb = _rebuy_info(code, s, _cur_px(code, t, hold))
            if _rb.get("same") and _rb["same"][0] >= 0:
                parts.append("R32同日溢价%+.2f%%(≥0)" % _rb["same"][0])
                trig.append("R32")
            if _rb.get("r20") and _rb["r20"][0] > 1.0:
                _pr = _rb["r20"][0]
                parts.append("R20跨日回补溢价%+.2f%%>1%%(隔%d日 卖%.2f，豁免须R20豁免+量比≥1.2+溢价≤5%%)" % (
                    _pr, _rb["r20"][1], _rb["r20"][2]))
                trig.append("R20")
            if _rb.get("r25") and _rb["r25"][0] >= 10.0:
                parts.append("R25止损回补溢价%+.2f%%≥10%%(隔%d日 止损价%.2f，豁免须R25豁免)" % (
                    _rb["r25"][0], _rb["r25"][1], _rb["r25"][2]))
                trig.append("R25")
        except Exception:
            pass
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
            if s.get("scanErr"):
                parts.append("快讯不可得(抓取失败:勿据「无利空」放行)")
    return "｜".join(parts), trig


def _buy_cap(s):
    """买入侧可执行性速算（2026-12-10 新增，只读）。

    严格复刻服务端 execute_approved 的裁剪口径（multi-market/server.py）：
      room     = max(0, 总资产×pos_cap% − 持仓市值)
      headroom = room × headroomBuffer(默认0.8)；若 headroom < minBuy ≤ room 则回退为 room
      budget   = min(现金×buyPct, room, headroom, 现金×0.98)
    budget < minBuyAmount 时服务端直接 drop 并记 rejected。
    12-10 cna 恒生电子即因此被拒（现金 5,478×35%≈1,917 < 2,000），而评审当时按
    「剩余额度 3,706」批了 BUY——口径不一致导致批出必然不可执行的单。
    注意：pos_cap 这里取 config.maxTotalPos；useRegime 开启时极端行情档位可能更紧，
    摘要只作提示，最终以服务端为准。
    """
    cfg = s.get("config") or {}
    hold = [h for h in (s.get("holdings") or []) if (h.get("shares") or 0) > 0]
    cash = s.get("cash", 0) or 0
    mv = sum((h.get("price") or 0) * (h.get("shares") or 0) for h in hold)
    total = cash + mv
    buy_pct = cfg.get("buyPct") or 0
    min_buy = cfg.get("minBuyAmount") or 0
    max_total = cfg.get("maxTotalPos") or 0
    try:
        buf = float(cfg.get("headroomBuffer", 0.8) or 0.8)
    except Exception:
        buf = 0.8
    buf = min(max(buf, 0.0), 1.0)
    room = max(0.0, max_total / 100.0 * total - mv) if max_total else 0.0
    headroom = room * buf
    if min_buy and headroom < min_buy <= room:
        headroom = room
    by_cash = cash * buy_pct / 100.0
    cap = min(by_cash, room, headroom, cash * 0.98)
    _td = datetime.date.today().strftime("%Y-%m-%d")
    bought = len([t for t in (s.get("trades") or [])
                  if (t.get("time") or "").startswith(_td) and (t.get("side") or "") == "买入"])
    return {
        "cash": cash, "mv": mv, "total": total, "buyPct": buy_pct, "minBuy": min_buy,
        "byCash": by_cash, "room": room, "headroom": headroom, "cap": cap,
        "bought": bought, "sameDayBuyMax": cfg.get("sameDayBuyMax"),
        "maxHold": cfg.get("maxHold"), "nHold": len(hold),
        "ok": cap >= min_buy if min_buy else True,
    }


CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE


def call(path, payload=None, timeout=120):
    """返回 (http_status, parsed_json_or_text)。

    2026-12-23：GET 请求遇到 SSL UNEXPECTED_EOF / 连接重置 / 超时（返回 st=0）时，
    内部最多自动重试 2 次（间隔 1.5s / 3s），避免单次抖动让整轮取数失败。
    POST 写请求不在本层自动重发（评审写回由 review() 的 _readback 回执核对保证不重复提交）。
    """
    data = None
    hdr = {"User-Agent": "intraday/2.0", "Connection": "close"}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        hdr["Content-Type"] = "application/json; charset=utf-8"
    attempts = 3 if data is None else 1
    last = (0, "")
    for i in range(attempts):
        req = urllib.request.Request(_url(path), data=data, headers=hdr,
                                     method="POST" if data is not None else "GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
                body = r.read().decode("utf-8", "ignore")
                try:
                    return r.status, json.loads(body)
                except Exception:
                    return r.status, body[:200]
        except urllib.error.HTTPError as e:
            text = e.read().decode("utf-8", "ignore")
            try:
                return e.code, json.loads(text)
            except ValueError:
                return e.code, text[:160]
        except Exception as e:
            last = (0, str(e)[:160])
            if i + 1 < attempts:
                time.sleep(1.5 * (i + 1))
    return last


def retry(path, payload=None, tries=2, timeout=120):
    last = (0, "")
    for i in range(tries):
        st, body = call(path, payload, timeout)
        if st == 200:
            return st, body
        last = (st, body)
        # st==0 为 SSL/网络传输层失败：幂等的 refresh/scan/state 重试安全（review_done 不走本函数）
        if st == 0 or st in (429, 502, 503, 504, 524):
            time.sleep(min(2 * (i + 1), 6))
            continue
        break
    return last


def hours_since(ts):
    if not ts:
        return -1.0
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return (datetime.datetime.now() - datetime.datetime.strptime(ts, fmt)).total_seconds() / 3600
        except Exception:
            continue
    return -1.0


def cycle(accounts, dry):
    print("== 盘中引擎 %s（%s）" % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "只看不写" if dry else "执行"))
    _states_seen = {}
    for acc in accounts:
        head = []
        if not dry:
            st1, _ = retry("/api/refresh?account=%s" % acc, {})
            st2, b2 = retry("/api/scan?account=%s" % acc, {}, tries=2, timeout=150)
            head.append("refresh %s｜scan %s" % (st1, st2 if st2 == 200 else "%s(%s)" % (st2, str(b2)[:60])))
        st3, s = call("/api/state?account=%s" % acc)
        if st3 != 200 or not isinstance(s, dict):
            print("[%s] state 取数失败 %s %s" % (acc, st3, str(s)[:80]))
            continue
        _states_seen[acc] = s
        hold = [h for h in (s.get("holdings") or []) if (h.get("shares") or 0) > 0]
        total = s.get("cash", 0) + sum((h.get("price") or 0) * (h.get("shares") or 0) for h in hold)
        cash_pct = (s.get("cash", 0) / total * 100) if total else 0
        reg = s.get("regime") or {}
        head.append("lastScan %s｜scanErr %s｜持仓 %d｜现金 %.1f%%｜regime %s(%s)" % (
            s.get("lastScan") or "-", s.get("scanErr") or "空", len(hold), cash_pct,
            reg.get("tier") or "-", reg.get("score")))
        print("\n[%s] %s" % (acc, "｜".join(head)))
        if s.get("scanErr"):
            # 2026-12-22（借鉴 DSA 数据块降级标记）：抓取失败 ≠ 无新闻。本轮不得把「无利空/无快讯」当裁决依据。
            print("  ⚠ 快讯不可得（%s）→ 本轮不以「无快讯/无利空」作裁决依据，note 附【快讯不可得:fetch_failed】"
                  % str(s["scanErr"])[:60])

        # 买入侧可执行性速算（2026-12-10）：服务端口径 = min(现金×buyPct, 剩余仓位额度)，
        # 低于 minBuyAmount 会在批准后当场 rejected。评审批 BUY 前必须看这一行。
        _cap = _buy_cap(s)
        print("  买入上限：现金%.0f×buyPct%s%%=%.0f｜剩余额度%.0f×缓冲=%.0f｜可下=%.0f｜minBuy %s → %s｜席位 %s/%s｜当日已买 %s/%s" % (
            _cap["cash"], _cap["buyPct"], _cap["byCash"], _cap["room"], _cap["headroom"],
            _cap["cap"], _cap["minBuy"],
            "可执行" if _cap["ok"] else "不足最小下单额，批BUY必被拒",
            _cap["nHold"], _cap["maxHold"], _cap["bought"], _cap["sameDayBuyMax"]))

        # 账户级熔断（2026-12-10 新增，借鉴 drawdown-circuit-breaker）：只用已实现盈亏，
        _cb = None
        try:
            import _risk as _RK
            _cb = _RK.circuit_breaker(s)
            _m = _cb.get("metrics") or {}
            print("  账户熔断：%s｜当日已实现 %+.0f｜本周 %+.0f｜本月 %+.0f｜连亏 %s 笔%s" % (
                _cb["recommendation"], _m.get("realized_pnl_today", 0),
                _m.get("realized_pnl_wtd", 0), _m.get("realized_pnl_mtd", 0),
                _m.get("consecutive_losses", 0),
                "" if _cb["recommendation"] == "TRADING_ALLOWED" else " → 建议本轮不开新仓"))
            for _r in _cb.get("triggered_rules") or []:
                print("    ⚠ %s：%s（至 %s）" % (_r["rule"], _r["detail"],
                                              _r["active_until"] or "数据修好为止"))
        except Exception as _e:
            print("  账户熔断：计算失败（%s），不影响本轮评审" % str(_e)[:60])

        pend = s.get("pendingReview") or []
        rev = s.get("reviewed") or {}
        waiting = [p for p in pend if (p.get("state") or "waiting") == "waiting"]
        appr = [p for p in pend if p.get("state") == "approved"]
        # 2026-11-28（用户拍板）：队列按 |delta| 降序呈现，delta≥4 标【优先】。
        # 此前按入队先后打印，快讯触发的低分票排在前、强票排在末尾；11-27 cna 大港股份
        # delta4.4 排在 6 席最后，收盘前最后一轮没轮到它，全天零裁决、零成交。
        waiting.sort(key=lambda p: -abs(p.get("delta") or 0))
        _npri = sum(1 for p in waiting if abs(p.get("delta") or 0) >= 4)
        _hold_map = {(h.get("code") or "").lower(): h for h in hold}
        _idx_t = _trend("sh000001" if acc != "us" else "usINX")
        _idx_pct = _idx_t[1] if _idx_t else None
        print("  waiting %d%s%s" % (len(waiting),
              ("（按|delta|降序，%d 条【优先】）" % _npri) if _npri else "（按|delta|降序）",
              "：" if waiting else ""))
        if waiting:
            print("  （每条候选下方「预检」由代码按实测值+config 算出，评审以此为准；⛔=已触发规则）")
            if any(p.get("candidateId") for p in waiting):
                print("  （写回须逐条复制这一轮的 candidateId；过期或缺 ID 须重扫，不得按代码补填）")
        for p in waiting:
            _pri = "【优先】" if abs(p.get("delta") or 0) >= 4 else ""
            c = p.get("council") or {}
            last = rev.get((p.get("code") or "").lower())
            age = hours_since(last) if last else -1
            _lrt = _brief_review(_last_review(s, p.get("code") or ""))
            cooldown = ("上次审 %.1fh前→冷却中%s" % (age, _lrt)) if 0 <= age < 1 else \
                       (("上次审 %.1fh前%s" % (age, _lrt)) if age >= 1 else "从未评审")
            tr = _trend(p.get("code") or "")
            trs = ("｜20日%+.0f%%｜日%+.1f%%" % tr) if tr else "｜20日-"
            # 2026-12-10：补量比/均线/20日新高，R24 与 R1 不再因缺数被迫按触发处理。
            # 2026-12-22：20日涨幅带基期日（当日 bar 入表后基期会前移，note 写清基期防口径翻转）；ATR14% 供 R45。
            _t = _tech(p.get("code") or "")
            if _t:
                _base = ("(基%s)" % _t["base"][5:]) if _t.get("base") else ""
                trs = "｜20日%+.0f%%%s｜日%+.1f%%" % (_t["ret20"], _base, _t["pct"])
                trs += "｜量比%s%s｜%s｜20日新高%s｜ATR%s" % (
                    ("%.2f" % _t["volRatio"]) if _t["volRatio"] else "-",
                    "（日K滞后，量比不可信）" if _t["stale"] else "",
                    "多头排列" if _t["bull"] else "均线非多头",
                    "是" if _t["newHigh20"] else "否",
                    ("%.1f%%" % _t["atrPct"]) if _t.get("atrPct") is not None else "-")
                if (p.get("code") or "").startswith("us"):
                    trs += "｜距20日高%+.0f%%" % _t.get("dd20", 0)
            else:
                trs += "｜量比-｜均线-"
            _cat = _earnings_news(p, s.get("news"))
            if _cat:
                trs += "｜业绩快讯:%s" % _cat
            print("   %-10s %-8s %s%s｜delta %s%s｜等 %sh｜初审 %s%s｜%s" % (
                p.get("code"), (p.get("name") or "")[:8], p.get("direction"), _pri,
                ("%.1f" % (p.get("delta") or 0)), trs,
                ("%.1f" % hours_since(p.get("queuedAt") or p.get("time"))),
                c.get("verdict") or "无",
                ("（%s）" % c.get("veto")) if c.get("veto") else "", cooldown))
            # 2026-12-05（A4）：满席「僵尸仓」腾位复核——服务端按 权重>20% + 近5日零成交 送审，
            # 评审须按 R31 给出「清仓腾位」或「豁免 HOLD + 下一轮阈值」，不得只写观察档。
            if p.get("zombie"):
                print("     └【满席腾位】%s（R31 依据：%s）" % (p.get("name"), p.get("reason") or ""))
            try:
                _pk_line, _trig = _precheck(p, s, _cap, _t, _hold_map, _idx_pct, _cb, total)
            except Exception as _e:
                _pk_line, _trig = "预检失败(%s)" % str(_e)[:40], []
            print("     └ 预检: %s%s" % (_pk_line, (" ｜⛔触发:" + "+".join(_trig)) if _trig else ""))
            if (p.get("direction") or "") == "买入":
                try:
                    _rb = _rebuy_info(p.get("code") or "", s, _cur_px(p.get("code") or "", _t, _hold_map))
                    print("     └ 回补留证(R17/R20/R25): %s" % _rb["line"])
                except Exception:
                    pass
            if p.get("candidateId"):
                print("     └ candidateId: %s" % p["candidateId"])
        # R39 熔断期强候选 TTL 保护（2026-12-23 复盘落地）：
        # 仅因 R39 被 HOLD 的强候选不再出队（在 --review 中拦截），此处打印 TTL 余量并留档。
        _cb_act, _cb_until, _cb_udt = _r39_status(_cb)
        _ttl_h = float((s.get("config") or {}).get("reviewTTLHours", 24) or 24)
        _wmap = {(p.get("code") or "").lower(): p for p in waiting}
        _prot_dirty = False
        _prot_all = _protect_load()
        _pc_map = {(p.get("code") or "").lower(): (_tech(p.get("code") or "") or {}) for p in waiting}
        for p in waiting:
            _tp = _pc_map.get((p.get("code") or "").lower()) or {}
            _only_r39 = False
            if _cb_act and _is_strong_buy(p, _tp):
                try:
                    _sb = _buy_gate({"code": p.get("code"), "verdict": "BUY", "action": "buy", "note": ""},
                                    s, p, _tp, _cap, _cb, _hold_map, total)
                    _only_r39 = set(r for r, _ in _sb) == {"R39"}
                except Exception:
                    _only_r39 = False
            if _cb_act and _only_r39:
                age_h = hours_since(p.get("queuedAt") or p.get("time"))
                rem_ttl = (_ttl_h - age_h) if age_h >= 0 else _ttl_h
                cb_rem = max(0.0, (_cb_udt - datetime.datetime.now()).total_seconds() / 3600.0) if _cb_udt else None
                _px = _cur_px(p.get("code") or "", _tp, _hold_map)
                if not dry:
                    _protect_put(acc, p, _tp, _px, _cb_until)
                    _prot_dirty = True
                if cb_rem is not None and rem_ttl < cb_rem + 0.5:
                    _ttl_note = "⚠ 剩余TTL约%.1fh < 熔断剩余约%.1fh，将在熔断解除前过期 → 已留档，解禁后优先补核（不写reviewed冷却，scan可直接重入队）" % (rem_ttl, cb_rem)
                else:
                    _ttl_note = "剩余TTL约%.1fh 可覆盖熔断期 → 熔断解除后首轮优先复核" % rem_ttl
                print("     🛡 R39保护 %s %s（δ%.1f/分量%d）：仅因熔断的 HOLD 由脚本自动留存不出队；%s" % (
                    p.get("code"), p.get("name"), float(p.get("delta") or 0),
                    len(_tp.get("comps") or []), _ttl_note))
        if not _cb_act:
            for _k, _row in sorted(_prot_all.items()):
                if _row.get("account") != acc or _row.get("releasedAnnouncedAt"):
                    continue
                _u = str(_row.get("unfreezeAt") or "")
                # 仅提示近 72h 内刚解禁的保护记录
                _age_rel = hours_since(_u) if _u else 999
                if not (0 <= _age_rel <= 72):
                    continue
                _c = (_row.get("code") or "").lower()
                _px_now = _cur_px(_c, _tech(_c), _hold_map)
                _p0 = _row.get("protectPrice") or _row.get("lastPrice")
                _chg_s = ("较保护时%+.1f%%" % ((_px_now / _p0 - 1) * 100)) if (_px_now and _p0) else "现价未知"
                _in_q = _c in _wmap
                print("  【R39解禁优先复核】%s %s：入保护 δ%.1f/分量%d，%s；%s" % (
                    _c, _row.get("name"), float(_row.get("delta") or 0), int(_row.get("nComp") or 0),
                    _chg_s, ("当前在 waiting 队列，本轮优先评审" if _in_q else "当前不在队列（若信号仍达标 scan 会自动重入队；未入队则不凭空写回）")))
                if not dry:
                    _row["releasedAnnouncedAt"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    _prot_all[_k] = _row
                    _prot_dirty = True
        if _prot_dirty and not dry:
            # 重新读盘后仅写入本次新增的 releasedAnnouncedAt 标记，避免覆盖上面循环里 _protect_put 写入的新记录
            _fresh = _protect_load()
            for _k, _row in _prot_all.items():
                if _row.get("releasedAnnouncedAt") and _k in _fresh:
                    _fresh[_k]["releasedAnnouncedAt"] = _row["releasedAnnouncedAt"]
            _protect_save(_fresh)
        if appr:
            print("  approved 待成交 %d：%s" % (len(appr), "、".join(
                "%s(等%.1fh)" % (p.get("name"), hours_since(p.get("reviewedAt") or p.get("time")))
                for p in appr)))
        # 持仓巡检（R22 依据 2026-11-20）：把「浮亏最深」与「止盈临界(累≥6%)」两只持仓直接印出来，
        # 并标注是否在 waiting 队列里——评审层只能对队列内 code 写回，队列外的巡检只做留痕。
        if hold:
            def _cum(h):
                c = h.get("cost") or 0
                return ((h.get("price") or 0) / c - 1) * 100 if c else 0.0
            _wq = {(p.get("code") or "").lower() for p in waiting}
            def _tag(h):
                return "在队列" if (h.get("code") or "").lower() in _wq else "未入队"
            _worst = min(hold, key=_cum)
            _near = sorted([h for h in hold if _cum(h) >= 6.0], key=_cum, reverse=True)[:2]
            _parts = ["最差 %s %s 累%+.2f%%/日%+.2f%%（%s）" % (
                _worst.get("code"), (_worst.get("name") or "")[:6], _cum(_worst),
                _worst.get("pct") or 0, _tag(_worst))]
            for h in _near:
                _parts.append("止盈临界 %s 累%+.2f%%（%s）" % (h.get("code"), _cum(h), _tag(h)))
            print("  持仓巡检：" + "｜".join(_parts))
        # 当日成交（R17 依据：同日止盈卖出后回买须过价差/量比门槛）
        _td = datetime.date.today().strftime("%Y-%m-%d")
        _todays = [t for t in (s.get("trades") or []) if (t.get("time") or "").startswith(_td)]
        if _todays:
            print("  当日成交 %d：%s" % (len(_todays), "、".join(
                "%s%s %s股@%s" % (t.get("side"), (t.get("name") or "")[:6], t.get("qty"), t.get("price"))
                for t in _todays[:12])))
    print("\n提示：评审结论写进 _reviews.json 后用 --review 一次批量写回，别逐条 curl。")
    if _states_seen and not dry:
        _hb("cycle", accounts=accounts, dry=False)
    try:
        import _manifest as _MF
        _cur, _lines = _MF.check(states=_states_seen or None, quiet=True)
        for _l in _lines:
            print(_l)
    except Exception as _e:
        print("manifest 检查失败：%s" % str(_e)[:60])


def _settle_report(acc, s):
    """flush 后的成交归因（2026-12-10 新增，只读）。

    为什么需要：flush 返回「无待成交」有三种截然不同的含义——
      (a) 真的都成交了；
      (b) 批准了但受现金/只数/当日限买限制，仍挂着（撞 approvedTTLHours）；
      (c) 批准后**当场被服务端 rejected** 并移入 expiredReviews（12-10 cna 恒生电子
          即此情形：现金 5,478×35%≈1,917 < minBuyAmount 2000）。
    只看「无待成交」会把 (c) 误报成 (b)，导致复盘归因错误。这里把三者分开打印。
    """
    _td = datetime.date.today().strftime("%Y-%m-%d")
    rej = [x for x in (s.get("expiredReviews") or [])
           if x.get("state") == "rejected" and str(x.get("time") or "").startswith(_td)]
    stuck = []
    for x in (s.get("reviewLog") or []):
        if not str(x.get("reviewedAt") or "").startswith(_td):
            continue
        if x.get("queued") and x.get("fillPrice") in (None, "", 0):
            if "已卖出" in str(x.get("outcome")) or "已买入" in str(x.get("outcome")):
                continue
            stuck.append(x)
    if rej:
        print("  ⚠ 批准后被服务端拒绝 %d：%s" % (len(rej), "、".join(
            "%s(%s) 原因：%s" % (x.get("name"), x.get("direction"), x.get("why")) for x in rej)))
    if stuck:
        print("  ⚠ 已批准但未成交 %d：%s" % (len(stuck), "、".join(
            "%s %s（%s）" % (x.get("name"), x.get("verdict"), x.get("outcome")) for x in stuck)))
    if not rej and not stuck:
        print("  成交归因：无被拒、无挂单")
    return len(rej), len(stuck)


def flush(accounts, rounds=2, gap=46):
    """催成交：评审写回后立刻 GET /api/state，触发服务端 maybe_catchup。

    为什么需要：
      execute_approved() 只在交易时段内生效，且只被 scan() 与「任意一次 GET」调用。
      --review 写回后若不再访问服务端，已批准的结论要等下一轮 scan（次日 9:40），
      中间隔着收盘，8h/24h 保质期直接作废——11-27 cna 大港股份 delta4.4 就是这样
      从 14:40 入队一路空转到收盘，全天零成交。
    注意：
      服务端节流是**全局** 45 秒（server._last_catchup 不分账户），多账户连查会被
      挡掉后一个，所以留 gap 秒再重试一次；仍待成交通常是现金/只数/当日限买受限，
      不是脚本失败。
      2026-12-10 起，结束前会额外打印「成交归因」，区分已成交 / 已批未成交 / 批准后被拒。
    """
    for acc in accounts:
        _last = None
        for i in range(rounds):
            st, s = call("/api/state?account=%s" % acc)
            if st != 200 or not isinstance(s, dict):
                print("[%s] flush 取数失败 %s %s" % (acc, st, str(s)[:80]))
                break
            _last = s
            pend = [p for p in (s.get("pendingReview") or []) if (p.get("state") or "") == "approved"]
            _td = datetime.date.today().strftime("%Y-%m-%d")
            _n = len([t for t in (s.get("trades") or []) if (t.get("time") or "").startswith(_td)])
            if not pend:
                print("[%s] flush 完成：无待成交（当日累计成交 %d 笔）" % (acc, _n))
                break
            names = "、".join("%s(%s)" % (p.get("name"), p.get("direction")) for p in pend[:6])
            if i == rounds - 1:
                print("[%s] flush 后仍待成交 %d：%s（现金/只数/当日限买受限，非脚本失败）"
                      % (acc, len(pend), names))
                break
            print("[%s] 待成交 %d，%ds 后重试：%s" % (acc, len(pend), gap, names))
            time.sleep(gap)
        if isinstance(_last, dict):
            _settle_report(acc, _last)


ROOT = os.path.dirname(os.path.abspath(__file__))
PENDING_FILE = os.path.join(ROOT, "_review_pending.json")
SUBMIT_LOG = os.path.join(ROOT, "_review_submitted.jsonl")
HB_FILE = os.path.join(ROOT, "snap", "heartbeat.json")


def _hb(stage, **info):
    """阶段心跳（2026-12-20）：每完成一段写 snap/heartbeat.json，供 `--health` 发现卡死/漏轮。"""
    try:
        os.makedirs(os.path.dirname(HB_FILE), exist_ok=True)
        with locked(HB_FILE, wait=60, who="_intraday.hb"):
            try:
                data = json.load(open(HB_FILE, encoding="utf-8"))
            except Exception:
                data = {}
            rec = {"ts": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "ok": True}
            rec.update(info)
            data[stage] = rec
            json.dump(data, open(HB_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    except Exception:
        pass


def _log_submitted(rec):
    """追加提交留痕（哈希链，见 _audit_chain.py）；链损坏只告警不阻断评审。"""
    try:
        import _audit_chain as _C
        _C.append_line(SUBMIT_LOG, "review", rec)
    except Exception as exc:
        print("  ⚠ 提交留痕失败：%s" % str(exc)[:80])


def _pending_load():
    try:
        rows = json.load(open(PENDING_FILE, encoding="utf-8"))
        return rows if isinstance(rows, list) else []
    except Exception:
        return []


def _pending_save(rows):
    try:
        json.dump(rows, open(PENDING_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    except Exception:
        pass


def _readback(acc, candidate_id, request_hash):
    """只按本次候选与请求指纹确认，不用股票代码和时间猜测。"""
    if not candidate_id or not request_hash:
        return {"landed": None, "why": "旧协议没有可核验的候选 ID 和请求指纹"}
    st, s = call("/api/review_receipt?account=%s&candidateId=%s" % (acc, candidate_id))
    if st != 200 or not isinstance(s, dict):
        return {"landed": None, "why": "回读失败 HTTP %s" % st}
    r = s.get("review") or {}
    if r.get("requestHash") == request_hash:
        return {"landed": True, "verdict": r.get("verdict"), "reviewedAt": r.get("reviewedAt")}
    return {"landed": False, "why": "找不到与本次请求一致的评审记录"}


def _buy_gate(it, s, pend_item, tech, cap, cb, hold_map, total):
    """确定性硬闸门（2026-12-20，借鉴 Vibe-Trading live/enforcement.py 的 fail-closed）。

    对 BUY/加仓逐条核可机械判定的规则 + 可执行性，返回 [(rule, msg)]，空=放行。
    2026-12-22（借鉴 DSA phase_decision_guardrail 的「核心数据降级 → 置信封顶/不执行」）：
    改为 fail-closed——tech 缺失 / 日K滞后(stale) / 量比或 ATR 取不到时，直接按 R44 拦下 BUY，
    不再「跳过技术面拦截」放行；R45：ATR14/现价 >5% 的高波动票禁买（30 日回测见
    deliverables/backtest-2026-12-22.md：放行后候选 n=28 均值 -11.6% vs 其余 -1.0%）。
    其余规则：R39 熔断 / R35 浮亏加仓 / R41 / R24 / R19 / R38 / R21 预算 / 当日限买。
    shortcut: R9 催化豁免需语义判断，闸门里只认「分量 ≥4」豁免 R19；满席不拦（swapGate 允许
              同轮先卖后买），由服务端把席位。
    """
    verdict = str(it.get("verdict") or "").upper()
    action = str(it.get("action") or "").lower()
    if verdict != "BUY" and action not in ("buy", "add"):
        return []
    p = pend_item or {}
    hold_map = hold_map or {}
    code = (it.get("code") or p.get("code") or "").lower()
    h = hold_map.get(code)
    t = tech or {}
    comps = t.get("comps") or []
    delta = p.get("delta")
    if delta is None:
        delta = (it.get("metrics") or {}).get("delta") or 0
    delta = float(delta)
    reason = str(p.get("reason") or "")
    pct, vr, r20 = t.get("pct"), t.get("volRatio"), t.get("ret20")
    atr_pct = t.get("atrPct")
    fresh = (bool(t) and not t.get("stale")
             and all(t.get(k) is not None for k in ("pct", "ret20", "volRatio", "atrPct")))
    out = []
    if cb and str(cb.get("recommendation") or "").upper() in ("HALTED", "COOLDOWN"):
        until = ""
        for r in cb.get("triggered_rules") or []:
            if r.get("active_until"):
                until = str(r["active_until"])[:19].replace("T", " ")
                break
        active = True
        if until:
            try:
                active = datetime.datetime.now() < datetime.datetime.strptime(until, "%Y-%m-%d %H:%M:%S")
            except Exception:
                active = True
        if active:
            out.append(("R39", "熔断期禁买（%s 至 %s）" % (cb.get("recommendation"), until[:16] or "另行通知")))
    if h and h.get("cost"):
        px = h.get("price") or t.get("last")
        if px and px < float(h["cost"]) * 0.9999:
            out.append(("R35", "浮亏加仓：现价 %.2f < 均价 %.2f" % (px, h["cost"])))
    # R20 / R25 跨日回补硬闸门（2026-12-23 补入，门槛严格对齐 prompt，不改阈值）：
    # 豁免条件严格按原条文——R20 须溢价≤5% 且量比≥1.2 且 note 带 R20豁免；R25 须量比≥1.5、溢价≤20% 且 note 带 R25豁免。
    try:
        _note = str(it.get("note") or "")
        _rb = _rebuy_info(code, s, _cur_px(code, t, hold_map))
        if _rb.get("r20") and _rb["r20"][0] > 1.0:
            _pr = _rb["r20"][0]
            _ok_ex = (_pr <= 5.0 and vr is not None and vr >= 1.2 and "R20豁免" in _note)
            if not _ok_ex:
                out.append(("R20", "跨日回补溢价 %+.2f%%>1%%（隔%d交易日，卖价 %s @%s），无有效 R20 豁免" % (
                    _pr, _rb["r20"][1], _fmt_p(_rb["r20"][2]), str(_rb["r20"][3])[5:16])))
        if _rb.get("r25") and _rb["r25"][0] >= 10.0:
            _pr = _rb["r25"][0]
            _ok_ex = (vr is not None and vr >= 1.5 and _pr <= 20.0 and "R25豁免" in _note)
            if not _ok_ex:
                out.append(("R25", "止损后追高回补溢价 %+.2f%%≥10%%（隔%d交易日，止损卖价 %s），无有效 R25 豁免" % (
                    _pr, _rb["r25"][1], _fmt_p(_rb["r25"][2]))))
    except Exception as _e:
        print("  ⚠ R20/R25 回补校验异常（%s），交服务端/复核" % str(_e)[:50])
    if not fresh:
        out.append(("R44", "数据降级（日K缺失/滞后或量比/ATR 不可得）→ 禁买"))
    else:
        if float(atr_pct) > 5.0:
            out.append(("R45", "ATR14 %.1f%% > 5%% 高波动 → 禁买" % float(atr_pct)))
        if r20 > 35.0:
            out.append(("R41", "近20日 %.0f%% > 35%%，R24 双豁免失效" % r20))
        elif r20 >= 25.0:
            dual = (pct is not None and 2.0 <= pct < 5.0 and vr is not None and vr >= 1.2)
            if not dual:
                out.append(("R24", "近20日 %.0f%% ≥25%%，当日 %s、量比 %s 未双确认" % (
                    r20, ("%+.1f%%" % pct) if pct is not None else "-",
                    ("%.2f" % vr) if vr is not None else "-")))
        if pct is not None:
            if pct <= -7.0:
                out.append(("R19", "当日 %.1f%% ≤ -7%%，跌停不追" % pct))
            elif (pct <= -3.0 and (vr is None or vr < 1.0) and delta < 3.0 and len(comps) < 4):
                out.append(("R19", "缩量下跌 当日 %.1f%% 量比 %s、δ%.1f<3.0" % (
                    pct, ("%.2f" % vr) if vr is not None else "-", delta)))
        if reason.startswith("快讯") and not (len(comps) >= 3 and delta >= 3.0):
            out.append(("R38", "快讯驱动 分量 %d/6 δ%.1f（需≥3 且 ≥3.0）" % (len(comps), delta)))
    if cap:
        if not cap.get("ok"):
            out.append(("R21", "可下 %.0f < minBuy %s" % (cap.get("cap", 0), cap.get("minBuy"))))
        if cap.get("sameDayBuyMax") is not None and cap.get("bought", 0) >= cap["sameDayBuyMax"]:
            out.append(("sameDayBuyMax", "当日已买 %s/%s" % (cap.get("bought"), cap.get("sameDayBuyMax"))))
    return out


def health(accounts=None, snap=None, max_cycle_h=3.0, stuck_h=6.0):
    """引擎健康检查（只读）：心跳是否新鲜 + 已批准单是否挂太久。

    借鉴 Vibe-Trading live/runtime/liveness.py：过期心跳=阶段失败；挂起的 approved
    超过 stuck_h 小时 = 执行缺口（正常 1 小时内下一轮 scan 应已消化）。**只报不补跑**。
    """
    accs = accounts or ALL
    ok = True
    try:
        hb = json.load(open(HB_FILE, encoding="utf-8"))
    except Exception:
        hb = {}
    for stage in ("cycle", "review", "flush"):
        r = hb.get(stage)
        if not r:
            print("心跳 %-6s：从未记录" % stage)
            continue
        age = hours_since(r.get("ts"))
        flag = ""
        if stage == "cycle" and age > max_cycle_h:
            flag = "  ⚠ 超过阈值 %.1fh" % max_cycle_h
            ok = False
        print("心跳 %-6s：%.2fh 前（%s）%s" % (stage, age, r.get("ts"), flag))
    if not hb.get("cycle"):
        ok = False
    states = {}
    for acc in accs:
        if snap:
            p = snap if os.path.isabs(snap) else os.path.join(ROOT, "snap", snap)
            try:
                states[acc] = json.load(open(os.path.join(p, "state_%s.json" % acc), encoding="utf-8"))
            except Exception:
                states[acc] = None
        else:
            st, s = call("/api/state?account=%s" % acc)
            states[acc] = s if st == 200 and isinstance(s, dict) else None
        s = states.get(acc)
        if not s:
            print("[%s] 取数失败" % acc)
            ok = False
            continue
        stuck = []
        for p in (s.get("pendingReview") or []):
            if p.get("state") != "approved":
                continue
            age = hours_since(p.get("reviewedAt") or p.get("time"))
            if age >= stuck_h:
                stuck.append("%s%s 等%.1fh" % (p.get("name"), p.get("direction"), age))
        if stuck:
            ok = False
            print("[%s] ⚠ 已批准挂起 %d：%s" % (acc, len(stuck), "、".join(stuck[:5])))
        else:
            print("[%s] approved 无挂起；waiting %d" % (
                acc, sum(1 for p in (s.get("pendingReview") or [])
                         if (p.get("state") or "waiting") == "waiting")))
    print("健康检查：%s" % ("OK" if ok else "有告警（见上）"))
    return 0 if ok else 1


def review(path):
    """批量写回评审结论。

    2026-12-08：结论已结构化（八态 action + metrics + qtyMode + ruleSet…），
    服务端有落库前确定性护栏——执行类结论缺必填字段会**拒收且不写冷却**。
    这里在 POST 前先本地跑同一套校验（sim_review.validate_review），把违规挡在
    本地、打印违规码，避免「白跑一轮 + 候选被服务端拒收」。
    2026-12-20 追加：
      · 确定性硬闸门（_buy_gate）：BUY 命中 R39/R35/R41/R24/R19/R38 或预算/限买不足 → 本地拒收不发送；
      · note 数值落地校验（_note_grounding）：数字与实测不符只告警，写进提交留痕；
      · 待写回标记（_review_pending.json）+ 失败/超时回读 reviewLog，已落库不重发、未落库等下轮重评；
      · 提交留痕走哈希链（_review_submitted.jsonl）。
    """
    items = json.load(open(path, encoding="utf-8"))
    if isinstance(items, dict):
        items = [items]
    try:
        sys.path.insert(0, os.path.join(ROOT, "multi-market"))
        import server as _srv
        _R = _srv.sim_review
    except Exception as exc:                       # 本地校验不可用 → 交给服务端
        _R = None
        print("  （本地预校验不可用：%s，直接写回）" % exc)
    ok = bad = protected_cnt = 0
    _state_cache = {}

    # 上次运行遗留的待确认写入：先回读归类，绝不自动重发
    leftovers = _pending_load()
    if leftovers:
        keep = []
        for e in leftovers:
            rb = _readback(e.get("account"), e.get("candidateId"), e.get("requestHash"))
            if rb.get("landed") is None and e.get("candidateId"):
                keep.append(e)
            print("  遗留待确认 %s %s（%s 提交）：%s" % (
                e.get("account"), e.get("code"), e.get("ts"),
                ("已落库 verdict=%s" % rb.get("verdict")) if rb.get("landed") else
                ("未落库（%s）" % rb.get("why")) if rb.get("landed") is False else rb.get("why")))
            _log_submitted({"time": e.get("ts"), "account": e.get("account"), "code": e.get("code"),
                            "verdict": e.get("verdict"), "respVerdict": rb.get("verdict"),
                            "ok": bool(rb.get("landed")), "http": 0, "readback": rb,
                            "candidateId": e.get("candidateId"), "requestHash": e.get("requestHash"),
                            "leftover": True})
        with locked(PENDING_FILE, wait=60, who="_intraday.pending"):
            _pending_save(keep)

    def _get_state(acc):
        if acc not in _state_cache:
            st, s = call("/api/state?account=%s&readOnly=1" % acc)
            _state_cache[acc] = s if (st == 200 and isinstance(s, dict)) else {}
        return _state_cache[acc]

    version_status, version = call("/api/version?account=us")
    if version_status != 200 or not isinstance(version, dict) or not isinstance(version.get("features"), list):
        print("无法确认服务端评审协议，本轮未提交")
        return 1
    require_id = "reviewCandidateId" in version["features"]
    _ctx_cache = {}

    def _ctx(acc):
        if acc in _ctx_cache:
            return _ctx_cache[acc]
        s = _get_state(acc) or {}
        hold = {(h.get("code") or "").lower(): h for h in (s.get("holdings") or [])
                if (h.get("shares") or 0) > 0}
        pend = {(p.get("code") or "").lower(): p for p in (s.get("pendingReview") or [])}
        total = float(s.get("cash") or 0) + sum(
            float(h.get("price") or 0) * float(h.get("shares") or 0) for h in hold.values())
        cap = _buy_cap(s) if s else {}
        cb = None
        try:
            if s:
                import _risk as _RK
                cb = _RK.circuit_breaker(s)
        except Exception:
            cb = None
        ctx = {"s": s, "hold": hold, "pend": pend, "total": total, "cap": cap, "cb": cb}
        _ctx_cache[acc] = ctx
        return ctx

    def _fill_delta(acc, it):
        """评审没写 metrics.delta 时，从队列条目补（服务端也会补，这里只是让本地预校验一致）。"""
        m = it.get("metrics")
        if require_id or (isinstance(m, dict) and m.get("delta") is not None):
            return it
        p = _ctx(acc)["pend"].get((it.get("code") or "").lower())
        d = (p or {}).get("delta")
        if d is None:
            return it
        it = dict(it)
        it["metrics"] = dict(m or {}, delta=d)
        return it

    for it in items:
        acc = it.get("account")
        if acc not in ALL:
            print("  跳过：account=%s 不是全名" % acc)
            bad += 1
            continue
        cid = it.get("candidateId")
        if require_id and not (isinstance(cid, str) and re.fullmatch(r"[0-9a-f]{32}", cid)):
            print("  跳过 %s：缺少本轮 waiting 清单里的 candidateId，请重扫重评" % it.get("code"))
            bad += 1
            continue
        if not require_id and cid:
            print("  跳过 %s：当前服务尚不支持候选 ID，不降级提交" % it.get("code"))
            bad += 1
            continue
        ctx = _ctx(acc)
        code = (it.get("code") or "").lower()
        pending = ctx["pend"].get(code)
        if require_id and (pending or {}).get("candidateId") != cid:
            pending = None
        waiting = pending and (pending.get("state") or "waiting") == "waiting"
        # 自动补齐 rebuy 留证结构化字段（2026-12-23）：避免 note 写到 R20/R25「回补/回买」时
        # 因自由文本正则未匹配三数字被服务端 rebuy_missing_evidence 拒收。有结构化 rebuy 时服务端直接采信。
        if waiting and not isinstance(it.get("rebuy"), dict):
            _nd = str(it.get("note") or "")
            if any(k in _nd for k in ("回补", "回买", "R20", "R25", "R17", "R32")) or str(it.get("verdict") or "").upper() == "BUY":
                _sells = [t for t in (ctx["s"].get("trades") or [])
                          if (t.get("code") or "").lower() == code
                          and str(t.get("side") or "") == "卖出" and (t.get("price") or 0) > 0]
                _sells.sort(key=lambda t: str(t.get("time") or ""), reverse=True)
                if _sells:
                    _t_tmp = None
                    try:
                        _t_tmp = _tech(code)
                    except Exception:
                        pass
                    _px_c = _cur_px(code, _t_tmp, ctx["hold"])
                    if _px_c:
                        it = dict(it, rebuy={"sellPrice": float(_sells[0]["price"]), "price": float(_px_c)})
        # R39 强候选不出队保护（2026-12-23）：熔断生效期间，若某 BUY 候选模拟 BUY 的硬拦截只有 R39，
        # 而评审给出的 HOLD 也是因熔断（note 含 R39/熔断），则不 POST review_done、不写冷却，让它留在 waiting 队列。
        # 这样既不违反 R39（熔断期绝不会买入），又避免强候选被出队作废；其余技术原因 HOLD 照常写回出队。
        if (waiting and str(it.get("verdict") or "").upper() == "HOLD"
                and (pending.get("direction") or "") == "买入"
                and _is_strong_buy(pending, None)):
            _cb_a, _cb_u, _ = _r39_status(ctx.get("cb"))
            _nt = str(it.get("note") or "")
            if _cb_a and ("R39" in _nt or "熔断" in _nt):
                _t_rb = None
                try:
                    _t_rb = _tech(code)
                except Exception:
                    _t_rb = None
                # 分量需用完整 tech 复核强候选口径
                if _is_strong_buy(pending, _t_rb):
                    _sim_buy = dict(it, verdict="BUY", action="buy", note="")
                    try:
                        _bb = _buy_gate(_sim_buy, ctx["s"], pending, _t_rb, ctx["cap"],
                                        ctx["cb"], ctx["hold"], ctx["total"])
                    except Exception:
                        _bb = [("R39", "fallback")]
                    if set(r for r, _ in _bb) == {"R39"}:
                        _px_now = _cur_px(code, _t_rb, ctx["hold"])
                        _protect_put(acc, pending, _t_rb, _px_now, _cb_u, _nt)
                        _log_submitted({"time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                        "account": acc, "code": it.get("code"), "verdict": "HOLD",
                                        "respVerdict": "PROTECTED_NOT_SENT", "ok": True, "http": 0,
                                        "r39Protected": True, "candidateId": cid})
                        protected_cnt += 1
                        print("  🛡 R39强候选留存 %-10s δ%.1f：模拟 BUY 仅触 R39（熔断至 %s）→ 不写 review_done 出队，保留 waiting 待解禁复核" % (
                            code, float(pending.get("delta") or 0), _cb_u[:16]))
                        continue
        if _R is not None and (not require_id or waiting):
            it = _fill_delta(acc, it)
            rv = _R.validate_review(it, {"reviewStrict": True, "ruleSetVersion": _R.RULE_SET_VERSION}, pending)
            if _R.should_reject(rv, {"reviewStrict": True}):
                print("  本地拒收 %-10s %s：%s" % (
                    it.get("code"), it.get("verdict"),
                    "；".join("%s(%s)" % (v["code"], v["msg"]) for v in rv["violations"])[:200]))
                bad += 1
                continue
            if rv["warnings"]:
                print("  ⚠ %-10s 警告：%s" % (
                    it.get("code"),
                    "；".join(w["code"] for w in rv["warnings"])[:120]))
        tech = None
        active = ctx["s"] and (not require_id or waiting)
        if require_id and not waiting:
            # 可能是已落库重试，也可能已过期，由服务端按同一 ID 判定，不重新取证。
            active = False
        try:
            if active and it.get("code"):
                tech = _tech(it.get("code"))
        except Exception:
            tech = None
        if active:
            blocks, gate_ok = [], False
            try:
                blocks = _buy_gate(it, ctx["s"], pending, tech, ctx["cap"],
                                   ctx["cb"], ctx["hold"], ctx["total"])
                gate_ok = True
            except Exception as exc:
                print("  ⚠ 硬闸门计算失败（%s），交服务端校验" % str(exc)[:50])
            if require_id and waiting and str(it.get("verdict") or "").upper() == "BUY":
                try:
                    import _forward_validation as _FV
                    _FV.observe(acc, pending, tech, blocks if gate_ok else None, _buy_gate, _tech)
                except Exception as exc:
                    print("  ⚠ 样本外观察记账失败：%s" % str(exc)[:80])
            if blocks:
                print("  ⛔ 硬拦截 %-10s %s：%s → 本地拒收、未发送" % (
                    it.get("code"), it.get("verdict"),
                    "；".join("[%s] %s" % (r, m) for r, m in blocks)[:200]))
                _log_submitted({"time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                "account": acc, "code": it.get("code"), "verdict": it.get("verdict"),
                                "respVerdict": None, "ok": False, "http": 0,
                                "blocked": "+".join(r for r, _ in blocks)})
                bad += 1
                continue
        grounding = None
        if active:
            try:
                import _note_grounding as _G
                ev = _G.build_evidence(ctx["s"], it, ctx["pend"].get(code), tech, ctx["hold"].get(code))
                g = _G.check(it.get("note"), ev)
                grounding = {"checked": g["checked"], "mismatches": g["mismatches"]}
                if not g["ok"]:
                    print("  ⚠ 数值不符 %-10s：%s" % (it.get("code"), _G.brief(g)))
            except Exception:
                grounding = None
        body = {k: it.get(k) for k in (
            "code", "verdict", "confidence", "note", "action", "ruleSet", "metrics",
            "qtyMode", "seatEffect", "veto", "exempt", "weightBase", "rebuy",
            "pricePlan", "sellReason", "candidateId") if it.get(k) is not None}
        ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        request_hash = hashlib.sha256(json.dumps(body, ensure_ascii=False,
                                                 sort_keys=True).encode("utf-8")).hexdigest()
        entry = {"id": "%s-%s" % (acc, request_hash), "account": acc,
                 "code": it.get("code"), "verdict": it.get("verdict"), "ts": ts,
                 "candidateId": cid, "requestHash": request_hash}
        with locked(PENDING_FILE, wait=60, who="_intraday.pending"):
            _pending_save([x for x in _pending_load() if x.get("id") != entry["id"]] + [entry])
        st, resp = call("/api/review_done?account=%s" % acc, body, timeout=45)
        good = bool(st == 200 and isinstance(resp, dict) and resp.get("ok")
                    and (not require_id or resp.get("candidateId") == cid))
        rb = None
        uncertain = (st == 0 or st >= 500 or (st == 200 and
                     (not isinstance(resp, dict) or (require_id and resp.get("ok") and
                                                     resp.get("candidateId") != cid))))
        if not good and uncertain:
            rb = _readback(acc, cid, request_hash)
            if rb.get("landed") is True:
                print("  回读 %s %s：已落库（verdict=%s；HTTP %s 但服务端已处理）→ 不重发"
                      % (acc, it.get("code"), rb.get("verdict"), st))
                good = True
            elif rb.get("landed") is False:
                print("  回读 %s %s：未落库（%s）→ 不自动重发，下轮重评"
                      % (acc, it.get("code"), rb.get("why")))
        if not (cid and rb and rb.get("landed") is None):
            with locked(PENDING_FILE, wait=60, who="_intraday.pending"):
                _pending_save([x for x in _pending_load() if x.get("id") != entry["id"]])
        if not good and isinstance(resp, dict) and resp.get("violations"):
            print("  服务端拒收 %-10s：%s" % (
                body.get("code"),
                "；".join(v.get("code", "?") for v in resp["violations"])[:160]))
        print("  %-16s %-10s %-6s %-7s → HTTP %s %s" % (
            acc, body.get("code"), body.get("verdict"), body.get("action") or "-",
            st, "ok" if good else str(resp)[:80]))
        _sv = None
        if isinstance(resp, dict):
            _sv = resp.get("verdict") or (resp.get("norm") or {}).get("verdict")
        if rb and rb.get("landed") is True:
            _sv = rb.get("verdict") or _sv
        _log_submitted({"time": ts, "account": acc, "code": body.get("code"),
                        "verdict": body.get("verdict"), "respVerdict": _sv,
                        "candidateId": cid, "requestHash": request_hash if cid else None,
                        "ok": good, "http": st, "readback": rb, "grounding": grounding})
        ok += 1 if good else 0
        bad += 0 if good else 1
    print("写回完成：%d 成功 / %d 失败（另有 %d 条 R39 强候选保护留存、未出队）" % (ok, bad, protected_cnt))
    _hb("review", accounts=sorted({str(it.get("account")) for it in items}), total=len(items),
        ok=ok, bad=bad, r39Protected=protected_cnt)
    return 0 if bad == 0 else 1


def settle_check(accounts):
    """收盘结算保底（只读判断 + 服务端幂等 /api/settle，2026-12-23 新增）。

    背景：线上 worker 在云端沙箱无请求时会挂起，且休市时段每 4h 才到期一次；
    A股 15:10 后、美股 09:00（冬令时）后若一直无请求，history 会一直缺最近一个已收盘交易日行。
    本函数严格复刻线上自动结算的安全窗口与幂等语义（/api/settle 不带 date_str，
    服务端 settle() 用 _closed_session_label 并在已结算时提前 return None，零副作用）：
      - 先读 state 比对 history 末行，已 >= 应有标签直接跳过（不 POST）；
      - 不在安全窗口（A股 15:10 后工作日；美股收盘后 09:05~16:55 冬令时 / 08:05~15:55 夏令时）不强写；
      - POST /api/settle 后重新 GET state 核验新增行并打印。
    """
    try:
        sys.path.insert(0, os.path.join(ROOT_DIR, "multi-market"))
        from sim_account import _closed_session_label as _csl, is_cn_holiday as _hol
        from sim_time import us_dst as _us_dst
    except Exception as _e:
        _csl = None
        _us_dst = None
        _hol = None
    now = datetime.datetime.now()
    hm = now.hour * 60 + now.minute
    out_ok = True
    for acc in accounts:
        st, s = call("/api/state?account=%s&readOnly=1" % acc, timeout=45)
        if st != 200 or not isinstance(s, dict):
            print("[settle] %s state 读取失败 HTTP %s" % (acc, st))
            out_ok = False
            continue
        is_us = (acc == "us")
        market = "us" if is_us else "cn"
        try:
            exp_label = _csl(market, now) if _csl else now.strftime("%Y-%m-%d")
        except Exception:
            exp_label = now.strftime("%Y-%m-%d")
        rows = sorted(s.get("history") or [], key=lambda r: r.get("date") or "")
        last_d = rows[-1]["date"] if rows else ""
        if is_us:
            if _us_dst is not None:
                dst = _us_dst(now)
            else:
                try:
                    from zoneinfo import ZoneInfo
                    dst = datetime.datetime.now(ZoneInfo("America/New_York")).dst() != datetime.timedelta(0)
                except Exception:
                    dst = False
            ope, close = (16 * 60, 8 * 60) if dst else (17 * 60, 9 * 60)
            in_win = (close + 5) <= hm < (ope - 5)
            win_desc = "08:05~15:55" if dst else "09:05~16:55"
        else:
            non_hol = (not _hol(now)) if _hol else True
            in_win = now.weekday() < 5 and non_hol and hm >= (15 * 60 + 10)
            win_desc = "工作日15:10后"
        if last_d >= exp_label:
            print("[settle] %s 已是最新（history 末行 %s = 应有 %s），零写入" % (acc, last_d, exp_label))
            continue
        if not in_win:
            print("[settle] %s history 末行 %s < 应有 %s，但当前不在安全结算窗口（%s），不强写" % (
                acc, last_d or "无", exp_label, win_desc))
            continue
        pst, pbody = call("/api/settle?account=%s" % acc, {}, timeout=90)
        st2, s2 = call("/api/state?account=%s&readOnly=1" % acc, timeout=45)
        new_last = ""
        new_total = None
        if st2 == 200 and isinstance(s2, dict) and (s2.get("history") or []):
            r_last = sorted(s2["history"], key=lambda r: r.get("date") or "")[-1]
            new_last, new_total = r_last.get("date") or "", r_last.get("total")
        if new_last >= exp_label and new_last > last_d:
            print("[settle] ✅ %s 补结算成功：%s（total %.2f，大盘记录标签 %s）" % (
                acc, exp_label, float(new_total or 0), new_last))
        else:
            print("[settle] ⚠ %s 已调 /api/settle（HTTP %s），history 末行仍为 %s（服务端幂等/窗口判断），未强写" % (
                acc, pst, new_last or last_d))
    return 0 if out_ok else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cycle", action="store_true")
    ap.add_argument("--accounts", default=",".join(ALL))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--review", default=None)
    ap.add_argument("--flush", action="store_true")
    ap.add_argument("--health", action="store_true")
    ap.add_argument("--settle", action="store_true", help="幂等检查并触发安全窗口内的收盘结算（无 LLM 成本）")
    ap.add_argument("--snap", default=None)
    args = ap.parse_args()
    if args.settle:
        accs = [a.strip() for a in args.accounts.split(",") if a.strip() in ALL]
        return settle_check(accs or None or ALL)
    if args.health:
        accs = [a.strip() for a in args.accounts.split(",") if a.strip() in ALL]
        return health(accs or None, args.snap)
    if args.review:
        return review(args.review)
    if args.flush:
        accs = [a.strip() for a in args.accounts.split(",") if a.strip() in ALL]
        if not accs:
            print("账户名必须是 us / cn_conservative / cn_aggressive")
            return 1
        flush(accs)
        _hb("flush", accounts=accs)
        return 0
    if args.cycle:
        accs = [a.strip() for a in args.accounts.split(",") if a.strip() in ALL]
        if not accs:
            print("账户名必须是 us / cn_conservative / cn_aggressive")
            return 1
        cycle(accs, args.dry_run)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
