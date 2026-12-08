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
    """
    for acc in accounts:
        for i in range(rounds):
            st, s = call("/api/state?account=%s" % acc)
            if st != 200 or not isinstance(s, dict):
                print("[%s] flush 取数失败 %s %s" % (acc, st, str(s)[:80]))
                break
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

    def _fill_delta(acc, it):
        """评审没写 metrics.delta 时，从队列条目补（服务端也会补，这里只是让本地预校验一致）。"""
        m = it.get("metrics")
        if isinstance(m, dict) and m.get("delta") is not None:
            return it
        if acc not in _delta_cache:
            st, s = call("/api/state?account=%s" % acc)
            pend = (s or {}).get("pendingReview") if isinstance(s, dict) else None
            _delta_cache[acc] = {(p.get("code") or "").lower(): p.get("delta")
                                 for p in (pend or [])}
        d = (_delta_cache.get(acc) or {}).get((it.get("code") or "").lower())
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
        if _R is not None:
            it = _fill_delta(acc, it)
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
