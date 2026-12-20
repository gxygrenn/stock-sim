# -*- coding: utf-8 -*-
"""投资论点账本（thesis ledger，借鉴 HKUDS/Vibe-Trading 的记忆/论点复核设计）。

要解决的老问题：R8 要求以「买入逻辑是否失效」作卖出依据，但买入理由只留在评审 note 里，
到期没人回头对照——涨了不知道为什么涨，跌了说不出逻辑破没破。

做法（纯本地，只读 state + 日K，不写任何线上数据）：
  · `--sync`  : 每个在持仓位一条 thesis：入场日/入场价（=成本价，含买入费）、买入逻辑
                （取该标的最新一条 BUY 评审 note，压成 ≤160 字）、失效条件、三个复核日
                （入场 +7 / +28 / +84 天 ≈ 1/4/12 周）。
  · `--review`: 到期复核**只用截至复核日的收盘价**（后面的行情一律截断，防未来函数），
                算相对基准（A股 sh000001 / 美股 usINX）的超额，落 hit/miss；同时检查
                期间最低价是否曾触及止损线。取不到数据记 unable，绝不编造。
  · 记忆纪律：thesis 是「保存下来的笔记」，不是证据——复核时所有数字都从日K 重新取。

用法：
  python _thesis.py                # sync + review + 打印
  python _thesis.py --snap 2026-12-19   # 从本地快照读 state（离线）
  python _thesis.py --list
shortcut: 每个 (账户, 标的) 一条论点，重新建仓不新建条目（重置入场信息）；
  复核日按自然日、基准只取单一指数；不接自动调度，需人工/复盘任务调用。
"""
import argparse
import datetime
import json
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "multi-market"))
sys.stdout.reconfigure(encoding="utf-8")

ACCOUNTS = ("us", "cn_conservative", "cn_aggressive")
OFFSETS = (7, 28, 84)                      # 自然日：约 1/4/12 周
BENCH = {"us": "usINX"}                    # 其余用 sh000001
LEDGER = os.path.join(ROOT, "snap", "theses.json")
_MAX_LOGIC = 160


def _bench_of(account):
    return BENCH.get(account, "sh000001")


def _d(s):
    return datetime.date(int(s[:4]), int(s[5:7]), int(s[8:10]))


def _iso(d):
    return d.strftime("%Y-%m-%d")


def _load(path=None):
    path = path or LEDGER
    try:
        with open(path, encoding="utf-8") as fp:
            d = json.load(fp)
        if isinstance(d, dict) and isinstance(d.get("theses"), dict):
            return d
    except Exception:
        pass
    return {"theses": {}}


def _save(ledger, path=None):
    path = path or LEDGER
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fp:
        json.dump(ledger, fp, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _episode(trades, code):
    """当前持仓这一段的建仓日（回到空仓后的第一笔买入）与累计买入均价。"""
    code = (code or "").lower()
    shares, start, cost_amt, bought = 0, None, 0.0, 0
    for t in sorted(trades or [], key=lambda x: str(x.get("time") or "")):
        if (t.get("code") or "").lower() != code:
            continue
        q = int(t.get("qty") or 0)
        if q <= 0:
            continue
        if t.get("side") == "买入":
            if shares <= 0:
                start, cost_amt, bought = str(t.get("time") or "")[:10], 0.0, 0
            shares += q
            cost_amt += float(t.get("amount") or (float(t.get("price") or 0) * q))
            bought += q
        else:
            shares -= min(q, shares)
            if shares <= 0:
                shares, start, cost_amt, bought = 0, None, 0.0, 0
    if bought <= 0:
        return None, None
    return start, cost_amt / bought


def _logic_of(review_log, code):
    """取该标的最新一条买入方向评审 note（压成一行，≤160 字）。"""
    code_l = (code or "").lower()
    best = None
    for r in review_log or []:
        if (r.get("code") or "").lower() != code_l:
            continue
        verdict = str(r.get("verdict") or "").upper()
        action = str(r.get("action") or "").lower()
        if not (verdict == "BUY" or action in ("buy", "add")):
            continue
        if best is None or str(r.get("reviewedAt") or "") >= str(best.get("reviewedAt") or ""):
            best = r
    if not best:
        return "无买入评审记录（自动/历史建仓）", None
    note = str(best.get("note") or "").replace("\n", " ").strip()
    if len(note) > _MAX_LOGIC:
        note = note[:_MAX_LOGIC] + "…"
    return note, str(best.get("reviewedAt") or "")


def sync(ledger, states, today=None, cfg_of=None):
    """按当前持仓建立/更新/结案 thesis。states={account: state}。返回变更计数。"""
    today = today or datetime.date.today()
    th = ledger.setdefault("theses", {})
    seen, created, closed = set(), 0, 0
    for acc in ACCOUNTS:
        s = states.get(acc)
        if not s:
            continue
        cfg = dict(s.get("config") or {})
        if cfg_of and acc in cfg_of:
            cfg.update(cfg_of[acc] or {})
        for h in s.get("holdings") or []:
            if (h.get("shares") or 0) <= 0:
                continue
            code = (h.get("code") or "").lower()
            key = "%s|%s" % (acc, code)
            seen.add(key)
            if key in th and th[key].get("status") == "open":
                continue                            # 已跟踪且未平仓：不覆盖原始论点
            if key in th:
                continue                            # 已结案的老论点不自动重开（避免覆盖历史记录）
            ed, _ = _episode(s.get("trades"), code)
            if not ed:
                continue
            logic, src = _logic_of(s.get("reviewLog"), code)
            entry = _d(ed)
            th[key] = {
                "account": acc, "code": code, "name": h.get("name") or "",
                "entryDate": ed, "entryPrice": round(float(h.get("cost") or h.get("price") or 0), 4),
                "shares": int(h.get("shares") or 0),
                "logic": logic, "logicSource": src,
                "invalidation": "累浮亏≤%.0f%% / 收盘跌破MA20 / %d个交易日复核无超额" % (
                    float(cfg.get("stopLossPct") or -6), OFFSETS[-1]),
                "stopLossPct": float(cfg.get("stopLossPct") or -6),
                "checkpoints": [{"offsetDays": o, "due": _iso(entry + datetime.timedelta(days=o))}
                                for o in OFFSETS],
                "reviews": {}, "status": "open", "createdAt": _iso(today),
            }
            created += 1
    for key, t in th.items():
        if t.get("status") == "open" and key not in seen:
            # 仅当该账户 state 可用时才结案（state 缺失可能只是取数失败）
            acc = t.get("account")
            if states.get(acc) is not None:
                t["status"] = "closed"
                t["closedDate"] = _iso(today)
                closed += 1
    return {"created": created, "closed": closed}


def review_due(ledger, today=None, klines=None, force=False):
    """复核到期的 thesis。klines: callable(code,n)->bars；缺省 server.fetch_kline（取数后按日期截断）。"""
    today = today or datetime.date.today()
    tstr = _iso(today)
    if klines is None:
        def klines(code, n=180):
            try:
                import server
                return list(server.fetch_kline(code, n) or [])
            except Exception:
                return []
    done = []
    for key, t in (ledger.get("theses") or {}).items():
        if t.get("status") != "open":
            continue
        for cp in t.get("checkpoints") or []:
            due = cp["due"]
            ck = str(cp["offsetDays"])
            if due > tstr:
                continue
            if not force and ck in (t.get("reviews") or {}):
                continue
            bars = klines(t["code"], 180)
            seg = [b for b in bars if str(b[0]) <= due]
            if not [b for b in seg if str(b[0]) >= t["entryDate"]]:
                t.setdefault("reviews", {})[ck] = {"status": "unable", "due": due,
                                                   "reason": "no_bar_before_due"}
                done.append((key, ck, "unable", None, None))
                continue
            # 基准取窗口与个股一致（entryDate ~ due），只用该区间内的收盘
            bb = klines(_bench_of(t["account"]), 180)
            r_stock = None
            sub = [b for b in seg if str(b[0]) >= t["entryDate"]]
            if sub and t["entryPrice"] > 0:
                # 以入场日的收盘还是入场价作基？用 thesis 的入场价（成本）作个股基准更贴近持仓收益
                r_stock = round((float(seg[-1][2]) / t["entryPrice"] - 1) * 100, 3)
            bench_ret = None
            bseg = [b for b in bb if str(b[0]) <= due]
            if len(bseg) >= 2:
                bstart = next((b for b in bseg if str(b[0]) >= t["entryDate"]), None)
                if bstart and float(bstart[2]) > 0:
                    bench_ret = round((float(bseg[-1][2]) / float(bstart[2]) - 1) * 100, 3)
            excess = round(r_stock - bench_ret, 3) if (r_stock is not None and bench_ret is not None) else None
            low = min((float(b[4]) for b in sub), default=None)
            sl = t.get("entryPrice") * (1 + float(t.get("stopLossPct") or -6) / 100.0)
            rec = {
                "status": "ok" if excess is not None else "partial",
                "due": due, "asOfClose": str(seg[-1][0]),
                "retPct": r_stock, "benchRetPct": bench_ret, "excessPct": excess,
                "result": ("hit" if excess > 0 else "miss") if excess is not None else "unable",
                "touchedStop": (low is not None and low <= sl) if low is not None else None,
                "note": "仅用 %s 及之前的收盘价" % due,
            }
            if bench_ret is None:
                rec["benchReason"] = "bench_unavailable_slice"
            t.setdefault("reviews", {})[ck] = rec
            done.append((key, ck, rec["result"], r_stock, excess))
    return done


def _fetch_states(snap=None):
    if snap:
        base = snap if os.path.isabs(snap) else os.path.join(ROOT, "snap", snap)
        out = {}
        for acc in ACCOUNTS:
            p = os.path.join(base, "state_%s.json" % acc)
            try:
                out[acc] = json.load(open(p, encoding="utf-8"))
            except Exception:
                out[acc] = None
        return out
    import _intraday as I
    out = {}
    for acc in ACCOUNTS:
        st, s = I.call("/api/state?account=%s" % acc)
        out[acc] = s if (st == 200 and isinstance(s, dict)) else None
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--snap", default=None, help="从 snap/<date>/ 读 state（离线）")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--no-sync", action="store_true")
    ap.add_argument("--no-review", action="store_true")
    ap.add_argument("--force-review", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    ledger = _load()
    if args.list:
        for k, t in ledger["theses"].items():
            print("%-28s %-6s 入%s@%.2f  %s  %s" % (
                k, t.get("status"), t.get("entryDate"), t.get("entryPrice"),
                " ".join("%s:%s" % (c, (t.get("reviews") or {}).get(str(o), {}).get("result", "-"))
                         for o in OFFSETS for c in [o]),
                (t.get("logic") or "")[:60]))
        return 0
    if not args.no_sync:
        states = _fetch_states(args.snap)
        r = sync(ledger, states)
        _save(ledger)
        print("thesis sync：新建 %d，结案 %d，共 %d 条" % (r["created"], r["closed"], len(ledger["theses"])))
    if not args.no_review:
        done = review_due(ledger, force=args.force_review)
        _save(ledger)
        print("thesis review：本次评估 %d 条" % len(done))
        for key, ck, res, r_stock, excess in done:
            print("  %-26s +%s天 结果=%-6s 收益=%s 超额=%s" % (
                key, ck, res, ("%+.2f%%" % r_stock) if r_stock is not None else "-",
                ("%+.2f%%" % excess) if excess is not None else "-"))
    if args.json:
        print(json.dumps(ledger, ensure_ascii=False)[:2000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
