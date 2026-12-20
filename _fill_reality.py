# -*- coding: utf-8 -*-
"""撮合真实性离线审计（2026-12-20，借鉴 Vibe-Trading paper/matching/rules.py 的拒绝顺序）。

为什么需要：模拟盘 sim_account.do_buy/do_sell 只校验最小金额/现金/持股数，
生产代码里 grep 不到 T+1 / 涨跌停 / 停牌 / 整手 —— 取决于真实规则下这些历史成交
根本不会成立。在改服务端撮合之前，先用历史 trades + 日K 逐笔回放量化「缺口有多大」。

核查项（A 股两账户）：
  lot_size    买入股数非 100 股整数倍（真实 A 股买入必须整手）
  t_plus_1    当日买入当日卖出（卖出股数超过昨日收盘持股）
  limit_band  成交价超出涨跌停价格带（主板 ±10%，创业板 30*/科创板 68* ±20%）
  suspended   当日无日K 或成交量为 0
  price_out   （warn，不计违规）成交价不在当日 [low, high]
US 账户：T+0、无涨跌停、1 股起 —— 只查 suspended / price_out(warn)。

只读：不写 state、不改服务端、不改任何参数。日K 取 multi-market/server.fetch_kline，
缓存 snap/kline_cache.json（当日有效）。ST 股 5% 价格带、分红除权除息未覆盖（shortcut）。

2026-12-19 三户快照首次回放：cn_conservative 74 笔 / cn_aggressive 103 笔里
**全部 86 笔 A 股买入都是非整手**（如 306 股、703 股），T+1 / 涨跌停 / 停牌 0 违规；
US 135 笔 0 违规。price_out 警告（CN 13 / US 27）为前复权价与原始成交价、盘后价的差，非违规。

用法:
  python _fill_reality.py [--snap 2026-12-19] [--json] [--no-cache] [--limit 8]
"""
import argparse
import datetime
import json
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
CACHE_FILE = os.path.join(ROOT, "snap", "kline_cache.json")
ACCOUNTS = ("us", "cn_conservative", "cn_aggressive")
sys.stdout.reconfigure(encoding="utf-8")

_KL = None
_CACHE = None
_NO_CACHE = False


def _klines(code, n=180):
    """本地日K（带文件缓存），结构 (date, open, close, high, low, vol)；取不到返回 []。"""
    global _KL, _CACHE
    today = datetime.date.today().isoformat()
    if _CACHE is None:
        try:
            _CACHE = json.load(open(CACHE_FILE, encoding="utf-8"))
        except Exception:
            _CACHE = {}
    hit = _CACHE.get(code)
    if not _NO_CACHE and hit and hit.get("fetched") == today and len(hit.get("bars") or []) >= n:
        return [tuple(b) for b in hit["bars"]]
    if _KL is None:
        sys.path.insert(0, os.path.join(ROOT, "multi-market"))
        import server as _srv
        _KL = _srv
    try:
        bars = [list(b) for b in (_KL.fetch_kline(code, n) or [])]
    except Exception:
        bars = []
    if bars:
        _CACHE[code] = {"fetched": today, "bars": bars}
    return [tuple(b) for b in bars]


def _save_cache():
    if _CACHE is not None:
        try:
            os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
            json.dump(_CACHE, open(CACHE_FILE, "w", encoding="utf-8"))
        except Exception:
            pass


def limit_pct(code):
    """A 股涨跌停幅度（%）：创业板/科创板 20，其余主板 10。ST 5% 未识别。"""
    return 20.0 if code.startswith(("sz30", "sh68")) else 10.0


def _bar_for(bars, d, market):
    if not bars:
        return None, None
    if market == "cn":
        for i, b in enumerate(bars):
            if b[0] == d:
                return b, (bars[i - 1] if i > 0 else None)
        return None, None
    # 美股：成交时间按北京时间记录，取 <= d 的最近一根日K（4 个自然日内才算有效）
    prev = None
    for b in bars:
        if b[0] <= d:
            prev = b
        else:
            break
    if not prev:
        return None, None
    try:
        gap = (datetime.date.fromisoformat(d) - datetime.date.fromisoformat(prev[0])).days
    except ValueError:
        gap = 99
    return (prev, None) if gap <= 4 else (None, None)


def _viol(v, kind, acc, t, detail):
    v.append({"kind": kind, "account": acc, "code": t.get("code"), "name": t.get("name"),
              "time": t.get("time"), "side": t.get("side"), "qty": t.get("qty"),
              "price": t.get("price"), "detail": detail})


def audit_account(acc, s, klines=None):
    klines = klines or _klines
    market = "us" if acc == "us" else "cn"
    trades = sorted([t for t in (s.get("trades") or []) if t.get("time")],
                    key=lambda t: str(t.get("time")))
    viol, warns = [], []
    pos, day, start_shares, sold_day = {}, None, {}, {}
    for t in trades:
        d = str(t.get("time"))[:10]
        if d != day:
            day = d
            start_shares = dict(pos)
            sold_day = {}
        code = t.get("code") or ""
        side = t.get("side") or ""
        qty = int(t.get("qty") or 0)
        px = float(t.get("price") or 0)
        bars = klines(code)
        bar, prev = _bar_for(bars, d, market)
        if bar is None:
            _viol(viol, "suspended", acc, t, "当日无日K或停牌（%s）" % d)
        else:
            low, high = float(bar[4]), float(bar[3])
            if px < low * 0.998 or px > high * 1.002:
                _viol(warns, "price_out", acc, t, "成交价 %.3f 在当日区间 [%.2f, %.2f] 外"
                      % (px, low, high))
            if market == "cn" and prev is not None and prev[2] > 0:
                pc = float(prev[2])
                lim = limit_pct(code)
                up = round(pc * (1 + lim / 100.0), 2) + 0.011
                dn = round(pc * (1 - lim / 100.0), 2) - 0.011
                if px > up or px < dn:
                    _viol(viol, "limit_band", acc, t, "成交价 %.3f 超出 %s±%.0f%% 带 [%.2f, %.2f]"
                          % (px, prev[0], lim, dn, up))
        if side == "买入":
            if market == "cn" and qty % 100 != 0:
                _viol(viol, "lot_size", acc, t, "买入 %d 股非 100 整数倍" % qty)
            pos[code] = pos.get(code, 0) + qty
        elif side == "卖出":
            if market == "cn":
                avail = start_shares.get(code, 0) - sold_day.get(code, 0)
                if qty > avail:
                    _viol(viol, "t_plus_1", acc, t, "卖 %d 股 > 昨日收盘持股 %d（超卖 %d 股）"
                          % (qty, max(avail, 0), qty - max(avail, 0)))
            sold_day[code] = sold_day.get(code, 0) + qty
            pos[code] = max(0, pos.get(code, 0) - qty)
    summary = {"trades": len(trades), "violations": len(viol), "warnings": len(warns),
               "byKind": {}, "warnByKind": {}}
    for x in viol:
        summary["byKind"][x["kind"]] = summary["byKind"].get(x["kind"], 0) + 1
    for x in warns:
        summary["warnByKind"][x["kind"]] = summary["warnByKind"].get(x["kind"], 0) + 1
    return {"account": acc, "summary": summary, "violations": viol, "warnings": warns}


def run(states, klines=None):
    rep = {"at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "accounts": {}}
    for acc in ACCOUNTS:
        s = states.get(acc)
        if not s:
            rep["accounts"][acc] = {"error": "state_unavailable"}
            continue
        rep["accounts"][acc] = audit_account(acc, s, klines)
    return rep


def fetch_states(snap=None):
    if snap:
        base = snap if os.path.isabs(snap) else os.path.join(ROOT, "snap", snap)
        out = {}
        for acc in ACCOUNTS:
            try:
                out[acc] = json.load(open(os.path.join(base, "state_%s.json" % acc), encoding="utf-8"))
            except Exception:
                out[acc] = None
        return out
    sys.path.insert(0, ROOT)
    import _intraday as I
    out = {}
    for acc in ACCOUNTS:
        st, s = I.call("/api/state?account=%s" % acc)
        out[acc] = s if (st == 200 and isinstance(s, dict)) else None
    return out


def brief(rep, limit=8):
    lines = []
    for acc, r in rep["accounts"].items():
        if r.get("error"):
            lines.append("[%s] 取数失败: %s" % (acc, r["error"]))
            continue
        sm = r["summary"]
        kinds = "｜".join("%s %d" % (k, v) for k, v in sorted(sm["byKind"].items())) or "无"
        lines.append("[%s] 成交 %d 笔｜违规 %d（%s）｜warn %d %s" % (
            acc, sm["trades"], sm["violations"], kinds, sm["warnings"],
            ("（" + "、".join("%s %d" % (k, v) for k, v in sm["warnByKind"].items()) + "）")
            if sm["warnByKind"] else ""))
        for x in r["violations"][:limit]:
            lines.append("    %s %s %s %s%d@%s %s" % (
                x["kind"], x["time"][:16], x["name"], x["side"], x["qty"], x["price"], x["detail"]))
        if len(r["violations"]) > limit:
            lines.append("    …另有 %d 条" % (len(r["violations"]) - limit))
    return lines


def main():
    ap = argparse.ArgumentParser(description="撮合真实性离线审计（只读）")
    ap.add_argument("--snap", default=None)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-cache", action="store_true")
    ap.add_argument("--limit", type=int, default=8)
    ap.add_argument("--save", default=None, help="把完整结果写到指定 json 路径")
    a = ap.parse_args()
    global _NO_CACHE
    _NO_CACHE = a.no_cache
    rep = run(fetch_states(a.snap))
    _save_cache()
    if a.save:
        os.makedirs(os.path.dirname(os.path.abspath(a.save)), exist_ok=True)
        json.dump(rep, open(a.save, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if a.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
        return 0
    print("撮合真实性审计（%s）" % rep["at"])
    for ln in brief(rep, a.limit):
        print(ln)
    return 0


if __name__ == "__main__":
    sys.exit(main())
