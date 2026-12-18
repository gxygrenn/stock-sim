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

_reviews.json 格式（2026-12-08 起结构化；服务端有落库前护栏，缺字段会被拒收）:
  [{"account":"us","code":"usPLTR","verdict":"HOLD","confidence":60,"note":"..."},
   {"account":"cn_aggressive","code":"sz000002","verdict":"SELL","confidence":72,
    "action":"reduce","qtyMode":"half","ruleSet":"R-set-v32",
    "metrics":{"delta":1.2,"r1":["多头排列"],"r1Count":1,"volRatio":0.8,"ret20":-3.1,"pct":-1.2},
    "note":"R23 提前减半…【R23减半:累-3.1%/日-1.2%/delta1.2/分量1】"}]

  字段约定：
    action      八态 buy/add/hold/watch/reduce/sell/avoid/alert（缺省按 verdict 推导）
    ruleSet     评审规则集版本，固定填 "R-set-v32"（改 R 口径必须升版）
    metrics     delta 必填（执行类）；r1 只能填六项封闭清单里的分量名
    qtyMode     卖出/减仓必填 half/partial/clear（half=只卖一半，不腾席位）
    weightBase  note 里出现仓位/权重百分比时必填（写清分母口径，R30）
    rebuy       回买/回补类必填 {sellPrice, price}（R32 同屏留证）
"""
import argparse
import datetime
import json
import re
import ssl
import sys
import time
import urllib.error
import urllib.request

BASE = "https://stock-sim-us.app.workbuddy.host"
SHARECODE = "6R7GBTHXQI"  # 2026-11-12 平台改版：所有请求必须带 sharecode，否则网关 403


def _url(path):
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


def _tech(code):
    """R1/R24 需要的客观量：量比、均线排列、是否 20 日新高。

    2026-12-10 新增。背景：摘要原先只给「20日涨幅 + 当日涨幅」，评审层拿不到量比，
    R24（涨幅透支）只能按「量比缺失 = 豁免无效」处理，R1 的六项分量也只能靠 pct 推断，
    造成大量假阴性（12-10 石头科技/山东威达即因此被判 HOLD）。
    日K 结构 = (date, open, close, high, low, vol)，取自本地 multi-market/server.py，
    与服务端同源，只读取数、不写回任何数据。

    2026-12-18：美股日K 末根永远落后一场（北京日盘中/美东盘中腾讯日K 当日不更新），
    量比一直被标「不可信」，R24 双确认与 R5 核验在 us 永不成立。改为：us 用腾讯实时
    行情 volume/(前5日均量×已开市时间占比) 算量比，现价代入 ret20/均线/新高；
    实时行情取不到时回退原日K 口径。A股保持原口径不变。

    返回 dict 或 None（取不到数据时）。字段：
      ret20/pct   20日涨幅%、当日涨幅%
      volRatio    当日成交量 / 前 5 个交易日均量（R24 阈值 1.2）
      ma5/ma10/ma20  均线值；bull = ma5>ma10>ma20（R1「多头排列」）
      newHigh20   收盘价是否 >= 近 20 日收盘最高（R1「20日新高」）
      dd20        现价距近 20 日收盘高点的回撤%（R40 阈值 ≥15%）
      date        最后一根 K 的日期（盘中若非当日，stale=True，量比不可信）
    """
    if code in _TECH_CACHE:
        return _TECH_CACHE[code]
    global _SERVER
    val = None
    try:
        if _SERVER is None:
            import os
            sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "multi-market"))
            import server as _srv
            _SERVER = _srv
        bars = _SERVER.fetch_kline(code, 30)
        if len(bars) >= 22:
            c = [b[2] for b in bars]
            v = [b[5] for b in bars]
            prev5 = v[-6:-1]
            avg5 = (sum(prev5) / len(prev5)) if prev5 else 0
            ma = lambda n: sum(c[-n:]) / n
            val = {
                "ret20": (c[-1] / c[-21] - 1) * 100,
                "pct": (c[-1] / c[-2] - 1) * 100,
                "volRatio": (v[-1] / avg5) if avg5 else None,
                "ma5": ma(5), "ma10": ma(10), "ma20": ma(20),
                "bull": ma(5) > ma(10) > ma(20),
                "newHigh20": c[-1] >= max(c[-20:]),
                "dd20": (c[-1] / max(c[-20:]) - 1) * 100,
                "date": bars[-1][0],
                "stale": bars[-1][0] != datetime.date.today().strftime("%Y-%m-%d"),
            }
            if code.startswith("us"):
                q = _live_quote(code)
                if q and q.get("ts") and q["price"] > 0 and q["vol"] > 0:
                    qd = q["ts"][:10]
                    et = _et_now()
                    hm = et.hour * 60 + et.minute
                    today = et.strftime("%Y-%m-%d")
                    if qd == today:
                        # 常规时段 9:30–16:00（570–960 分钟）：量比按已开市时间折算，前 20 分钟设下限
                        frac = max((hm - 570) / 390.0, 0.05) if 570 <= hm < 960 else 1.0
                    elif hm < 570:
                        frac = 1.0        # 盘前：行情为上一场收盘，完整日量比有效
                    else:
                        frac = None       # 行情滞后不止一场，放弃
                    prior = [b[5] for b in bars if b[0] < qd][-5:]
                    if frac and len(prior) == 5 and sum(prior) > 0:
                        closes = [b[2] for b in bars if b[0] < qd] + [q["price"]]
                        if len(closes) >= 21:
                            ma = lambda n: sum(closes[-n:]) / n
                            val.update({
                                "ret20": (closes[-1] / closes[-21] - 1) * 100,
                                "pct": q["pct"],
                                "volRatio": q["vol"] / (sum(prior) / 5.0 * frac),
                                "ma5": ma(5), "ma10": ma(10), "ma20": ma(20),
                                "bull": ma(5) > ma(10) > ma(20),
                                "newHigh20": closes[-1] >= max(closes[-20:]),
                                "dd20": (closes[-1] / max(closes[-20:]) - 1) * 100,
                                "date": qd,
                                "stale": not (qd == today or hm < 570),
                            })
    except Exception:
        val = None
    _TECH_CACHE[code] = val
    return val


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
    """返回 (http_status, parsed_json_or_text)"""
    data = None
    hdr = {"User-Agent": "intraday/2.0"}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        hdr["Content-Type"] = "application/json; charset=utf-8"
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
        return e.code, (e.read().decode("utf-8", "ignore")[:160] or "")
    except Exception as e:
        return 0, str(e)[:160]


def retry(path, payload=None, tries=2, timeout=120):
    last = (0, "")
    for i in range(tries):
        st, body = call(path, payload, timeout)
        if st == 200:
            return st, body
        last = (st, body)
        if st in (502, 503, 504, 524):
            time.sleep(5)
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
        hold = [h for h in (s.get("holdings") or []) if (h.get("shares") or 0) > 0]
        total = s.get("cash", 0) + sum((h.get("price") or 0) * (h.get("shares") or 0) for h in hold)
        cash_pct = (s.get("cash", 0) / total * 100) if total else 0
        reg = s.get("regime") or {}
        head.append("lastScan %s｜scanErr %s｜持仓 %d｜现金 %.1f%%｜regime %s(%s)" % (
            s.get("lastScan") or "-", s.get("scanErr") or "空", len(hold), cash_pct,
            reg.get("tier") or "-", reg.get("score")))
        print("\n[%s] %s" % (acc, "｜".join(head)))

        # 买入侧可执行性速算（2026-12-10）：服务端口径 = min(现金×buyPct, 剩余仓位额度)，
        # 低于 minBuyAmount 会在批准后当场 rejected。评审批 BUY 前必须看这一行。
        _cap = _buy_cap(s)
        print("  买入上限：现金%.0f×buyPct%s%%=%.0f｜剩余额度%.0f×缓冲=%.0f｜可下=%.0f｜minBuy %s → %s｜席位 %s/%s｜当日已买 %s/%s" % (
            _cap["cash"], _cap["buyPct"], _cap["byCash"], _cap["room"], _cap["headroom"],
            _cap["cap"], _cap["minBuy"],
            "可执行" if _cap["ok"] else "不足最小下单额，批BUY必被拒",
            _cap["nHold"], _cap["maxHold"], _cap["bought"], _cap["sameDayBuyMax"]))

        # 账户级熔断（2026-12-10 新增，借鉴 drawdown-circuit-breaker）：只用已实现盈亏，
        # 阈值 日亏2% / 连亏2笔冷却24h / 周5% / 月8% 均为未校准默认值。
        # 这是**建议**：本轮若为 HALTED/COOLDOWN，评审应把新开仓改判 HOLD，
        # 卖出侧（R8/R10/R13/R14/R18/R23）不受影响。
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
        print("  waiting %d%s%s" % (len(waiting),
              ("（按|delta|降序，%d 条【优先】）" % _npri) if _npri else "（按|delta|降序）",
              "：" if waiting else ""))
        for p in waiting:
            _pri = "【优先】" if abs(p.get("delta") or 0) >= 4 else ""
            c = p.get("council") or {}
            last = rev.get((p.get("code") or "").lower())
            age = hours_since(last) if last else -1
            cooldown = ("上次审 %.1fh前→冷却中" % age) if 0 <= age < 1 else \
                       (("上次审 %.1fh前" % age) if age >= 1 else "从未评审")
            tr = _trend(p.get("code") or "")
            trs = ("｜20日%+.0f%%｜日%+.1f%%" % tr) if tr else "｜20日-"
            # 2026-12-10：补量比/均线/20日新高，R24 与 R1 不再因缺数被迫按触发处理。
            _t = _tech(p.get("code") or "")
            if _t:
                trs = "｜20日%+.0f%%｜日%+.1f%%" % (_t["ret20"], _t["pct"])
                trs += "｜量比%s%s｜%s｜20日新高%s" % (
                    ("%.2f" % _t["volRatio"]) if _t["volRatio"] else "-",
                    "（日K滞后，量比不可信）" if _t["stale"] else "",
                    "多头排列" if _t["bull"] else "均线非多头",
                    "是" if _t["newHigh20"] else "否")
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


def review(path):
    """批量写回评审结论。

    2026-12-08：结论已结构化（八态 action + metrics + qtyMode + ruleSet…），
    服务端有落库前确定性护栏——执行类结论缺必填字段会**拒收且不写冷却**。
    这里在 POST 前先本地跑同一套校验（sim_review.validate_review），把违规挡在
    本地、打印违规码，避免「白跑一轮 + 候选被服务端拒收」。
    """
    items = json.load(open(path, encoding="utf-8"))
    if isinstance(items, dict):
        items = [items]
    try:
        import os
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "multi-market"))
        import server as _srv
        _R = _srv.sim_review
    except Exception as exc:                       # 本地校验不可用 → 交给服务端
        _R = None
        print("  （本地预校验不可用：%s，直接写回）" % exc)
    ok = bad = 0
    _delta_cache = {}
    _state_cache = {}

    def _get_state(acc):
        if acc not in _state_cache:
            st, s = call("/api/state?account=%s" % acc)
            _state_cache[acc] = s if (st == 200 and isinstance(s, dict)) else {}
        return _state_cache[acc]

    def _fill_delta(acc, it):
        """评审没写 metrics.delta 时，从队列条目补（服务端也会补，这里只是让本地预校验一致）。"""
        m = it.get("metrics")
        if isinstance(m, dict) and m.get("delta") is not None:
            return it
        if acc not in _delta_cache:
            s = _get_state(acc)
            pend = (s or {}).get("pendingReview")
            _delta_cache[acc] = {(p.get("code") or "").lower(): p.get("delta")
                                 for p in (pend or [])}
        d = (_delta_cache.get(acc) or {}).get((it.get("code") or "").lower())
        if d is None:
            return it
        it = dict(it)
        it["metrics"] = dict(m or {}, delta=d)
        return it

    def _buy_precheck(acc, it):
        """BUY 落库前的可执行性预检（2026-12-10 新增，只读、不阻断）。

        服务端批准后按 min(现金×buyPct, 剩余仓位额度) 裁剪，低于 minBuyAmount 会直接
        rejected；当日已买满 sameDayBuyMax 同样会被挡。12-10 cna 恒生电子就是评审按
        「剩余额度 3,706」批 BUY、实际现金口径只有 1,917 而被拒。这里提前把结论喊出来，
        由评审层自己改判 HOLD，脚本不替评审做决定。
        """
        if str(it.get("verdict") or "").upper() != "BUY":
            return
        s = _get_state(acc)
        if not s:
            return
        cap = _buy_cap(s)
        if not cap["ok"]:
            print("  ⚠ %-10s BUY 不可执行：可下 %.0f < minBuy %s（现金%.0f×%s%%=%.0f，剩余额度%.0f×缓冲=%.0f）→ 建议改判 HOLD"
                  % (it.get("code"), cap["cap"], cap["minBuy"], cap["cash"], cap["buyPct"],
                     cap["byCash"], cap["room"], cap["headroom"]))
        if cap["sameDayBuyMax"] is not None and cap["bought"] >= cap["sameDayBuyMax"]:
            print("  ⚠ %-10s 当日限买已用尽：已买 %d/%s → 批 BUY 也会被挡"
                  % (it.get("code"), cap["bought"], cap["sameDayBuyMax"]))

    for it in items:
        acc = it.get("account")
        if acc not in ALL:
            print("  跳过：account=%s 不是全名" % acc)
            bad += 1
            continue
        if _R is not None:
            it = _fill_delta(acc, it)
            _buy_precheck(acc, it)
            rv = _R.validate_review(it, {"reviewStrict": True, "ruleSetVersion": _R.RULE_SET_VERSION})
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
        body = {k: it.get(k) for k in (
            "code", "verdict", "confidence", "note", "action", "ruleSet", "metrics",
            "qtyMode", "seatEffect", "veto", "exempt", "weightBase", "rebuy",
            "pricePlan", "sellReason") if it.get(k) is not None}
        st, resp = call("/api/review_done?account=%s" % acc, body, timeout=45)
        good = st == 200 and isinstance(resp, dict) and resp.get("ok")
        if not good and isinstance(resp, dict) and resp.get("violations"):
            print("  服务端拒收 %-10s：%s" % (
                body.get("code"),
                "；".join(v.get("code", "?") for v in resp["violations"])[:160]))
        print("  %-16s %-10s %-6s %-7s → HTTP %s %s" % (
            acc, body.get("code"), body.get("verdict"), body.get("action") or "-",
            st, "ok" if good else str(resp)[:80]))
        ok += 1 if good else 0
        bad += 0 if good else 1
    print("写回完成：%d 成功 / %d 失败" % (ok, bad))
    return 0 if bad == 0 else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cycle", action="store_true")
    ap.add_argument("--accounts", default=",".join(ALL))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--review", default=None)
    ap.add_argument("--flush", action="store_true")
    args = ap.parse_args()
    if args.review:
        return review(args.review)
    if args.flush:
        accs = [a.strip() for a in args.accounts.split(",") if a.strip() in ALL]
        if not accs:
            print("账户名必须是 us / cn_conservative / cn_aggressive")
            return 1
        flush(accs)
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
