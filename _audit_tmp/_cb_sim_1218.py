# -*- coding: utf-8 -*-
"""回放 _risk.circuit_breaker：现行口径 vs 候选口径（小额<1% / 部分减仓 不计连亏）。
只读 snap/*/state_*.json，不改任何线上数据。"""
import json, os, sys, datetime, glob

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import _risk as RK


def terminal_events_v2(s):
    """返回终局事件，带 full_exit / pnlPct 字段。部分减仓判定：卖后当时仍持股>0。"""
    hold = {h["code"]: h.get("shares", 0) for h in (s.get("holdings") or []) if h.get("shares", 0) > 0}
    trades = sorted([t for t in (s.get("trades") or []) if t.get("time")], key=lambda x: x["time"])
    # 反向走一遍：得出每笔卖出的 shares_after
    remain = dict(hold)
    after = {}
    for i in range(len(trades) - 1, -1, -1):
        t = trades[i]
        c = t.get("code") or ""
        cur = remain.get(c, 0)
        if t.get("side") == "卖出":
            after[i] = cur
            remain[c] = cur + (t.get("qty") or 0)
        elif t.get("side") == "买入":
            remain[c] = max(0, cur - (t.get("qty") or 0))
    groups, bad = {}, []
    for i, t in enumerate(trades):
        if t.get("side") != "卖出":
            continue
        pnl, tm = t.get("pnl"), str(t.get("time") or "")
        if not isinstance(pnl, (int, float)) or isinstance(pnl, bool):
            bad.append(t)
            continue
        key = ((t.get("code") or ""), tm[:10])
        g = groups.setdefault(key, {"code": t.get("code"), "name": t.get("name"), "date": tm[:10],
                                    "pnl": 0.0, "last_time": tm, "legs": 0,
                                    "shares_after": 0, "pct_sum": 0.0, "reasons": []})
        g["pnl"] += float(pnl)
        g["legs"] += 1
        g["shares_after"] = max(g["shares_after"], after.get(i, 0))
        g["pct_sum"] += float(t.get("pnlPct") or 0.0)
        g["reasons"].append(str(t.get("reason") or "")[:24])
        if tm > g["last_time"]:
            g["last_time"] = tm
    evs = sorted(groups.values(), key=lambda x: x["last_time"])
    for e in evs:
        e["pnlPct"] = e["pct_sum"] / max(1, e["legs"])
        e["full_exit"] = e["shares_after"] == 0
    return evs, bad


def cb_replay(s, kind):
    """kind: base=现行; small1=小额<1%不计; partial=部分减仓不计; both=两者都不计"""
    size = s.get("cash", 0) + sum((h.get("price") or 0) * (h.get("shares") or 0) for h in (s.get("holdings") or []) if (h.get("shares") or 0) > 0)
    evs, bad = terminal_events_v2(s)
    events = []
    for e in evs:
        if e["pnl"] >= 0:
            events.append(e)
            continue
        tiny = abs(e["pnlPct"]) < 1.0
        part = not e["full_exit"]
        skip = False
        if kind in ("small1", "both") and tiny:
            skip = True
        if kind in ("partial", "both") and part:
            skip = True
        events.append(dict(e, skipped=skip))
    # 连续亏损（跳过 skipped 的亏损事件，不打断也不计数→ 视为不存在）
    streak, last_loss = 0, None
    for e in reversed(events):
        if e.get("skipped"):
            continue
        if e["pnl"] < 0:
            streak += 1
            if last_loss is None:
                last_loss = e
        else:
            break
    until = None
    if streak >= 2 and last_loss:
        lt = datetime.datetime.strptime(last_loss["last_time"], "%Y-%m-%d %H:%M:%S")
        until = (lt + datetime.timedelta(hours=24)).isoformat(timespec="seconds")
    return {"streak": streak, "until": until, "last_loss": last_loss and (last_loss["name"], last_loss["last_time"], last_loss["pnl"], last_loss["pnlPct"], last_loss["full_exit"]), "evs": events}


def main():
    days = sorted(d for d in os.listdir(os.path.join(ROOT, "snap")) if d.startswith("2026-12-"))
    for acc in ("us", "cn_conservative", "cn_aggressive"):
        print("=" * 20, acc)
        for d in days:
            p = os.path.join(ROOT, "snap", d, "state_%s.json" % acc)
            if not os.path.exists(p):
                continue
            s = json.load(open(p, encoding="utf-8"))
            try:
                base = RK.circuit_breaker(s, as_of=datetime.datetime.strptime(d + " 15:00", "%Y-%m-%d %H:%M"))
                b_on = base["recommendation"] != "TRADING_ALLOWED"
                b_until = next((r["active_until"] for r in base["triggered_rules"] if r["rule"] == "losing_streak_cooldown"), None)
            except Exception as ex:
                b_on, b_until = None, str(ex)[:30]
            row = {}
            for k in ("small1", "partial", "both"):
                r = cb_replay(s, k)
                row[k] = (r["streak"], r["until"])
            print(" %s base_cool=%s until=%s | small1=%s partial=%s both=%s" % (d, b_on, b_until, row["small1"], row["partial"], row["both"]))
        # 事件明细（用最新快照）
        s = json.load(open(os.path.join(ROOT, "snap", days[-1], "state_%s.json" % acc), encoding="utf-8"))
        r = cb_replay(s, "base")
        for e in r["evs"]:
            if e["pnl"] < 0:
                print("   loss", e["date"], e["name"], round(e["pnl"], 2), round(e["pnlPct"], 2), "full" if e["full_exit"] else "PART", e["reasons"][0][:24])


if __name__ == "__main__":
    main()
