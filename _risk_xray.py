# -*- coding: utf-8 -*-
"""组合风险透视（2026-12-20，借鉴 Vibe-Trading backtest/risk_xray.py + correlation.py）。

回答此前没人看的问题：
  · 单账户集中度：第一大持仓 / 前三大 / 行业（pool.tags 首项）权重与 HHI；
  · 风险形状：历史净值（state.history）的最大回撤、日波动、最差单日（尾部）；
  · 跨账户同向暴露：三账户共同持有的标的、合并后的行业敞口；
  · 相关性簇：持仓日收益两两相关 Top N（日K 取不到则跳过，不编造）。

只读：不写 state、不改服务端、不改任何参数。缺数据的项给 null 并在 notes 里写明。
用法:
  python _risk_xray.py [--snap 2026-12-19] [--json] [--no-kline] [--save snap/xray/<date>.json]
"""
import argparse
import datetime
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
ACCOUNTS = ("us", "cn_conservative", "cn_aggressive")
sys.stdout.reconfigure(encoding="utf-8")


def _industry(pool_map, code):
    tags = str((pool_map.get(code) or {}).get("tags") or "")
    return tags.split(",")[0].strip() if tags else "未分类"


def concentration(s, pool_map):
    hs = [h for h in (s.get("holdings") or []) if (h.get("shares") or 0) > 0]
    cash = float(s.get("cash") or 0)
    mv = sum(float(h.get("price") or 0) * int(h.get("shares") or 0) for h in hs)
    total = cash + mv
    if total <= 0:
        return {"error": "total<=0"}
    ws = sorted((float(h.get("price") or 0) * int(h.get("shares") or 0) / total * 100
                 for h in hs), reverse=True)
    ind = {}
    for h in hs:
        w = float(h.get("price") or 0) * int(h.get("shares") or 0) / total * 100
        k = _industry(pool_map, h.get("code"))
        ind[k] = ind.get(k, 0.0) + w
    ind_sorted = sorted(ind.items(), key=lambda kv: -kv[1])
    hhi = sum(x * x for x in ws) / 100.0 if ws else 0.0
    return {
        "total": round(total, 2), "cashPct": round(cash / total * 100, 1),
        "posPct": round(mv / total * 100, 1), "nHold": len(hs),
        "top1": round(ws[0], 1) if ws else None,
        "top3": round(sum(ws[:3]), 1) if ws else None,
        "hhi": round(hhi, 1),
        "industries": [{"name": k, "weight": round(v, 1)} for k, v in ind_sorted[:6]],
        "topIndustry": ind_sorted[0][0] if ind_sorted else None,
        "topIndustryPct": round(ind_sorted[0][1], 1) if ind_sorted else None,
    }


def equity_risk(s):
    hist = [x for x in (s.get("history") or []) if x.get("total")]
    if len(hist) < 3:
        return {"error": "history<3"}
    tots = [float(x["total"]) for x in hist]
    peak, mdd = tots[0], 0.0
    for v in tots:
        peak = max(peak, v)
        if peak > 0:
            mdd = min(mdd, (v / peak - 1) * 100)
    rets = [tots[i] / tots[i - 1] - 1 for i in range(1, len(tots)) if tots[i - 1] > 0]
    if len(rets) >= 2:
        mu = sum(rets) / len(rets)
        vol = math.sqrt(sum((r - mu) ** 2 for r in rets) / (len(rets) - 1)) * math.sqrt(252) * 100
    else:
        vol = None
    return {"days": len(tots), "from": hist[0].get("date"), "to": hist[-1].get("date"),
            "total": round(tots[-1], 2), "maxDrawdownPct": round(mdd, 2),
            "annVolPct": round(vol, 1) if vol is not None else None,
            "worstDayPct": round(min(rets) * 100, 2) if rets else None,
            "bestDayPct": round(max(rets) * 100, 2) if rets else None,
            "downDays": sum(1 for r in rets if r < 0), "upDays": sum(1 for r in rets if r > 0)}


def cross_account(states, pool_map):
    by_code, by_ind = {}, {}
    for acc in ACCOUNTS:
        s = states.get(acc) or {}
        hs = [h for h in (s.get("holdings") or []) if (h.get("shares") or 0) > 0]
        total = float(s.get("cash") or 0) + sum(
            float(h.get("price") or 0) * int(h.get("shares") or 0) for h in hs)
        if total <= 0:
            continue
        for h in hs:
            w = float(h.get("price") or 0) * int(h.get("shares") or 0) / total * 100
            code = h.get("code")
            e = by_code.setdefault(code, {"code": code, "name": h.get("name"),
                                          "accounts": {}, "sumW": 0.0})
            e["accounts"][acc] = round(w, 1)
            e["sumW"] += w
            k = _industry(pool_map, code)
            ie = by_ind.setdefault(k, {"industry": k, "accounts": {}, "sumW": 0.0, "codes": set()})
            ie["accounts"][acc] = ie["accounts"].get(acc, 0.0) + w
            ie["sumW"] += w
            ie["codes"].add(code)
    shared = sorted([{"code": c, "name": e["name"], "accounts": e["accounts"],
                      "sumW": round(e["sumW"], 1)}
                     for c, e in by_code.items() if len(e["accounts"]) >= 2],
                    key=lambda x: -x["sumW"])
    inds = sorted([{"industry": k, "accounts": {a: round(w, 1) for a, w in e["accounts"].items()},
                    "sumW": round(e["sumW"], 1), "codes": len(e["codes"])}
                   for k, e in by_ind.items()], key=lambda x: -x["sumW"])
    return {"sharedHoldings": shared, "industryExposure": inds}


def _returns_of(bars, n=60):
    closes = [b[2] for b in bars][-(n + 1):]
    return [closes[i] / closes[i - 1] - 1 for i in range(1, len(closes)) if closes[i - 1] > 0]


def _corr(a, b):
    n = min(len(a), len(b))
    if n < 20:
        return None
    a, b = a[-n:], b[-n:]
    ma, mb = sum(a) / n, sum(b) / n
    va = sum((x - ma) ** 2 for x in a)
    vb = sum((y - mb) ** 2 for y in b)
    if va <= 0 or vb <= 0:
        return None
    cov = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    return cov / math.sqrt(va * vb)


def correlations(states, klines_fn, top=8, min_corr=0.6):
    codes = {}
    for acc in ACCOUNTS:
        for h in ((states.get(acc) or {}).get("holdings") or []):
            if (h.get("shares") or 0) > 0:
                codes[h.get("code")] = h.get("name")
    rets, missing = {}, []
    for c in sorted(codes):
        bars = klines_fn(c) if klines_fn else []
        r = _returns_of(bars or [])
        if len(r) >= 20:
            rets[c] = r
        else:
            missing.append(c)
    keys = sorted(rets)
    pairs = []
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            c = _corr(rets[keys[i]], rets[keys[j]])
            if c is not None:
                pairs.append({"a": keys[i], "b": keys[j], "corr": round(c, 2)})
    pairs.sort(key=lambda x: -x["corr"])
    return {"pairs": pairs[:top], "highCorr": [p for p in pairs if p["corr"] >= min_corr],
            "missing": missing}


def analyze(states, klines_fn=None, use_kline=True):
    snap = states.get("us") or next((states[a] for a in ACCOUNTS if states.get(a)), {})
    pool_map = {}
    for acc in ACCOUNTS:
        for p in ((states.get(acc) or {}).get("pool") or []):
            if p.get("code"):
                pool_map.setdefault(p["code"], p)
    rep = {"at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "accounts": {}}
    for acc in ACCOUNTS:
        s = states.get(acc)
        if not s:
            rep["accounts"][acc] = {"error": "state_unavailable"}
            continue
        rep["accounts"][acc] = {"concentration": concentration(s, pool_map),
                                "equity": equity_risk(s)}
    rep["crossAccount"] = cross_account(states, pool_map)
    if use_kline:
        rep["correlation"] = correlations(states, klines_fn)
    return rep


def _default_klines(code):
    sys.path.insert(0, os.path.join(ROOT, "multi-market"))
    sys.path.insert(0, ROOT)
    import _intraday as I
    try:
        if I._SERVER is None:
            import server as _srv
            I._SERVER = _srv
        return list(I._SERVER.fetch_kline(code, 80) or [])
    except Exception:
        return []


def _n(x, fmt="%.1f"):
    return "-" if x is None else fmt % x


def brief(rep):
    out = []
    for acc, r in rep["accounts"].items():
        if r.get("error"):
            out.append("[%s] %s" % (acc, r["error"]))
            continue
        c, e = r["concentration"], r["equity"]
        out.append("[%s] 仓位 %s%%｜现金 %s%%｜top1 %s%% top3 %s%% HHI %s｜最大行业 %s %s%%（%s）"
                   % (acc, _n(c["posPct"]), _n(c["cashPct"]), _n(c["top1"]), _n(c["top3"]),
                      _n(c["hhi"], "%.0f"), c["topIndustry"] or "-", _n(c["topIndustryPct"]),
                      "、".join("%s %.0f%%" % (x["name"], x["weight"]) for x in c["industries"][:3])))
        if e.get("error"):
            out.append("    风险：%s" % e["error"])
        else:
            out.append("    风险：最大回撤 %.2f%%｜年化波动 %s%%｜最差单日 %s%%｜跌/涨 %d/%d 日（%s~%s）"
                       % (e["maxDrawdownPct"], _n(e["annVolPct"]), _n(e["worstDayPct"]),
                          e["downDays"], e["upDays"], e["from"], e["to"]))
    ca = rep["crossAccount"]
    sh = ca["sharedHoldings"]
    out.append("跨账户共同持仓 %d 只：%s" % (len(sh), "；".join(
        "%s[%s] 合计%.1f%%" % (x["name"], "/".join("%s %.0f%%" % (a, w) for a, w in x["accounts"].items()),
                            x["sumW"]) for x in sh[:6]) or "无"))
    out.append("合并行业敞口 Top5：%s" % "；".join(
        "%s %.1f%%" % (x["industry"], x["sumW"]) for x in ca["industryExposure"][:5]))
    cr = rep.get("correlation")
    if cr:
        hc = cr["highCorr"]
        out.append("相关性：日收益相关 Top %d 对（≥0.6 共 %d 对）%s"
                   % (len(cr["pairs"]), len(hc),
                      "：" + "；".join("%s~%s %.2f" % (p["a"], p["b"], p["corr"]) for p in cr["pairs"][:5])
                      if cr["pairs"] else ""))
        if cr["missing"]:
            out.append("    无日K跳过 %d 只：%s" % (len(cr["missing"]), "、".join(cr["missing"][:8])))
    return out


def main():
    ap = argparse.ArgumentParser(description="组合风险透视（只读）")
    ap.add_argument("--snap", default=None)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-kline", action="store_true")
    ap.add_argument("--save", default=None)
    a = ap.parse_args()
    states = {}
    for acc in ACCOUNTS:
        try:
            if a.snap:
                p = os.path.join(ROOT, "snap", a.snap, "state_%s.json" % acc)
                states[acc] = json.load(open(p, encoding="utf-8"))
            else:
                sys.path.insert(0, ROOT)
                import _intraday as I
                st, s = I.call("/api/state?account=%s" % acc)
                states[acc] = s if st == 200 and isinstance(s, dict) else None
        except Exception:
            states[acc] = None
    rep = analyze(states, _default_klines, use_kline=not a.no_kline)
    if a.save:
        os.makedirs(os.path.dirname(os.path.abspath(a.save)), exist_ok=True)
        json.dump(rep, open(a.save, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if a.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
    else:
        print("组合风险透视（%s）" % rep["at"])
        for ln in brief(rep):
            print(ln)
    return 0


if __name__ == "__main__":
    main()
