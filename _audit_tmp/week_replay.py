# -*- coding: utf-8 -*-
"""上周（2026-12-12~12-19）反事实回放：新硬闸门 + 数值落地校验。只读本地快照与日K缓存。"""
import json, os, sys
sys.path.insert(0, r"C:/Users/49928/WorkBuddy/2026-09-30-19-04-40")
sys.stdout.reconfigure(encoding="utf-8")
ROOT = r"C:/Users/49928/WorkBuddy/2026-09-30-19-04-40"
import _intraday as I
import _note_grounding as G

K = json.load(open(os.path.join(ROOT, "snap", "kline_cache.json"), encoding="utf-8"))
KM = {c.lower(): c for c in K}


def bars(code):
    c = KM.get(str(code).lower())
    return (K.get(c) or {}).get("bars") or [] if c else []


def replay_positions(trades, upto):
    """重放 trades 到 upto（含）时点的持仓 {code: (shares, cost)}。"""
    pos = {}
    for t in sorted(trades or [], key=lambda x: str(x.get("time") or "")):
        if str(t.get("time") or "") >= upto:
            break
        c = (t.get("code") or "").lower()
        q = int(t.get("qty") or 0); p = float(t.get("price") or 0)
        if q <= 0 or p <= 0:
            continue
        cur = pos.get(c) or [0, 0.0]
        if t.get("side") == "买入":
            cur[1] = (cur[1] * cur[0] + p * q) / (cur[0] + q)
            cur[0] += q
        else:
            cur[0] = max(0, cur[0] - q)
            if cur[0] == 0:
                cur[1] = 0.0
        pos[c] = cur
    return {c: (v[0], v[1]) for c, v in pos.items() if v[0] > 0}


def gate_for(r, s, hold_map):
    """用评审当时的 metrics 重组的 tech 跑 _buy_gate。"""
    m = r.get("metrics") or {}
    r1 = m.get("r1") or []
    tech = {
        "pct": m.get("pct"), "ret20": m.get("ret20"), "volRatio": m.get("volRatio"),
        "comps": r1, "stale": m.get("volRatio") is None, "last": r.get("priceAtReview"),
    }
    pend = {"code": r.get("code"), "delta": m.get("delta"), "reason": ""}
    cap = {"ok": True}
    out = I._buy_gate({"code": r.get("code"), "verdict": "BUY", "metrics": {"delta": m.get("delta")}},
                      s, pend, tech, cap, None, hold_map, 100000)
    return tech, out


for acc in ("us", "cn_conservative", "cn_aggressive"):
    s = json.load(open(os.path.join(ROOT, "snap", "2026-12-19", "state_%s.json" % acc), encoding="utf-8"))
    rw = [r for r in (s.get("reviewLog") or []) if str(r.get("reviewedAt", ""))[:10] >= "2026-12-12"]
    buys = [r for r in rw if str(r.get("verdict")).upper() == "BUY"]
    print("=" * 70)
    print("[%s] 上周评审 %d 条，BUY %d 条" % (acc, len(rw), len(buys)))
    for r in buys:
        ts = str(r.get("reviewedAt"))
        pos = replay_positions(s.get("trades"), ts)
        hold_map = {c: {"cost": v[1], "price": r.get("priceAtReview"), "shares": v[0], "peak": v[1]}
                    for c, v in pos.items()}
        tech, out = gate_for(r, s, hold_map)
        c = (r.get("code") or "").lower()
        held = pos.get(c)
        b = bars(r.get("code"))
        lc = b[-1][2] if b else None
        px = r.get("priceAtReview")
        fwd = (lc / px - 1) * 100 if (lc and px) else None
        print("  %s %-10s %s px=%.2f%s  fwd(→12-18)=%s" % (
            ts, r.get("code"), r.get("name"), px or 0,
            ("  持仓中 cost=%.2f shares=%d" % (held[1], held[0])) if held else "  新开仓",
            ("%+.2f%%" % fwd) if fwd is not None else "NA"))
        print("     delta=%s r1=%s pct=%s ret20=%s vr=%s" % (
            (r.get("metrics") or {}).get("delta"), (r.get("metrics") or {}).get("r1"),
            tech["pct"], tech["ret20"], tech["volRatio"]))
        print("     闸门 →", "放行" if not out else "拦截：" + "；".join("%s %s" % (a, b) for a, b in out))
        if out and held is None and lc and px:
            pass
        if out and held:
            loss = held[0] * (lc - px) if lc else 0
            print("     被拦影响：不动这笔，持仓 %.0f 股 × (%.2f→%.2f) = %+.0f 元" % (held[0], px, lc, -loss))

    # 数值落地校验 as-of 回放（用当时 metrics 重建证据；持仓/成本按成交重放到该时点）
    tot_checked = tot_bad = 0
    bads = []
    for r in rw:
        ts = str(r.get("reviewedAt"))
        m = r.get("metrics") or {}
        pos = replay_positions(s.get("trades"), ts)
        hold_map = {c: {"cost": v[1], "price": r.get("priceAtReview"), "shares": v[0], "peak": v[1]}
                    for c, v in pos.items()}
        h = hold_map.get((r.get("code") or "").lower())
        tech = {
            "pct": m.get("pct"), "ret20": m.get("ret20"), "volRatio": m.get("volRatio"),
            "last": r.get("priceAtReview"),
            "stale": m.get("volRatio") is None,
        }
        # 用快照日的现金/持仓做总资产的近似（取当日最近快照）
        d = ts[:10]
        tot_checked += 1
        ev = G.build_evidence(s, r, {"delta": m.get("delta")}, tech, h)
        res = G.check(r.get("note"), ev)
        if not res["ok"]:
            tot_bad += 1
            bads.append((ts, r.get("code"), r.get("name"), res["mismatches"]))
    print("  note 数值校验（as-of）：%d 条，%d 条有别扭" % (tot_checked, tot_bad))
    for ts, code, name, mm in bads[:12]:
        print("    %s %s %s: %s" % (ts[:16], code, name,
                                    "；".join("%s 写%s/实测%s" % (x["field"], x["stated"], x["actual"]) for x in mm[:3])))
