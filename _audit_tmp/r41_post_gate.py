# -*- coding: utf-8 -*-
"""对照：R41 新样本（12-18 17:12 后）在 t-20/t-21 两种 20 日涨幅口径下的触发，并调用实际 _buy_gate。"""
import json
import sys

ROOT = r"C:/Users/49928/WorkBuddy/2026-09-30-19-04-40"
sys.path.insert(0, ROOT)
sys.path.insert(0, ROOT + "/multi-market")
sys.stdout.reconfigure(encoding="utf-8")
import _intraday as I

K = json.load(open(ROOT + "/snap/kline_cache.json", encoding="utf-8"))
KM = {c.lower(): c for c in K}


def bars(c):
    k = KM.get(c.lower())
    return (K.get(k) or {}).get("bars") or [] if k else []


s = json.load(open(ROOT + "/snap/2026-12-19/state_us.json", encoding="utf-8"))
rw = [r for r in s["reviewLog"] if str(r.get("reviewedAt")) >= "2026-12-18 17:12:00"]


def tech_of(code, px, back):
    b = bars(code)
    prior = [x for x in b if x[0] < "2026-12-18"]
    c = [x[2] for x in prior] + [px]
    return {"pct": (px / prior[-1][2] - 1) * 100,
            "ret20": (c[-1] / c[-1 - back] - 1) * 100,
            "volRatio": None, "comps": [], "last": px, "stale": False}


for conv, back in (("t-20(append live)", 20), ("t-21(server premarket)", 21)):
    fired = {}
    for r in rw:
        code = r["code"]
        if not bars(code):
            continue
        px = float(r.get("priceAtReview") or 0)
        t = tech_of(code, px, back)
        if t["ret20"] > 25:
            fired.setdefault(code, []).append((r["reviewedAt"][11:16], round(px, 2), round(t["ret20"], 1)))
    print("==", conv, "触发股票", len(fired), {k: v[0] for k, v in fired.items()})
for r in rw:
    if str(r.get("verdict")).upper() == "BUY":
        code = r["code"]
        px = float(r.get("priceAtReview") or 0)
        for conv, back in (("t-20", 20), ("t-21", 21)):
            t = tech_of(code, px, back)
            out = I._buy_gate({"code": code, "verdict": "BUY", "metrics": {"delta": 2.7}}, s,
                              {"code": code, "delta": 2.7, "reason": "技术"}, t,
                              {"ok": True}, None, {}, 100000)
            print("BUY", code, r["reviewedAt"], conv, "px", px, "r20 %.1f%%" % t["ret20"], "gate:", out)

for code, ts in (("usCSCO", "2026-12-18 17:38:44"), ("usSHOP", "2026-12-18 23:38:41"),
                 ("usNET", "2026-12-18 22:39:32"), ("usIBM", "2026-12-18 23:38:41"),
                 ("usPLTR", "2026-12-18 23:38:42")):
    r = [x for x in rw if x["code"] == code and x["reviewedAt"] == ts][0]
    px = float(r["priceAtReview"])
    t = tech_of(code, px, 20)
    out = I._buy_gate({"code": code, "verdict": "BUY", "metrics": {"delta": 3.0}}, s,
                      {"code": code, "delta": 3.0, "reason": "技术"}, t,
                      {"ok": True}, None, {}, 100000)
    print("hypo BUY", code, ts[11:16], "px", px, "r20 %.1f%%" % t["ret20"], "->", out)
