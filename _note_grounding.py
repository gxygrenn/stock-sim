# -*- coding: utf-8 -*-
"""评审 note 的数值落地校验（2026-12-20，借鉴 Vibe-Trading desk/figures.py + grounding）。

问题：note 里的「量比 / 20日涨幅 / 累计浮亏 / 权重 / 现价 / delta」全靠 LLM 自报，
R24/R41/R30/R10/R31 的判定全建立在这些数字上，写错了没人发现。
做法：用本轮 state / 队列 / 日K 建一张证据表（每字段一个实测值），
把 note 里带上下文的数字解析出来逐项比对，对不上的标 mismatch；
证据缺失（None）时跳过，绝不猜。**只告警不拦截**（正则解析自由文本有误报风险，
是否拦截交给 `_intraday.py --review` 的确定性硬闸门）。

用法（独立跑）:
  python _note_grounding.py --snap 2026-12-19          # 抽查快照 reviewLog 最近 30 条
"""
import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))

# (field, 正则, 绝对容差, 相对容差, 取绝对值比较)
PATTERNS = [
    ("delta", r"(?:delta|δ)\s*[=＝:：]?\s*(-?\d+(?:\.\d+)?)", 0.06, 0.0, False),
    ("pct", r"当日\s*(?:涨跌幅?|跌幅|涨幅|pct)?\s*([+-]?\d+(?:\.\d+)?)\s*%", 0.25, 0.05, False),
    ("ret20", r"(?:近)?20\s*日(?:涨幅|已涨|累计)?\s*[=:：]?\s*([+-]?\d+(?:\.\d+)?)\s*%", 0.6, 0.03, False),
    ("volRatio", r"量比\s*[=≈:：]?\s*(\d+(?:\.\d+)?)", 0.08, 0.03, False),
    ("cum", r"(?:累计(?:浮亏|浮盈)?|累|浮亏|浮盈)\s*[=:：]?\s*([+-]?\d+(?:\.\d+)?)\s*%", 0.3, 0.03, False),
    ("weight", r"权重\s*[=≈:：]?\s*(\d+(?:\.\d+)?)\s*%", 0.6, 0.03, False),
    ("posPct", r"总仓位\s*[=≈:：]?\s*(\d+(?:\.\d+)?)\s*%", 0.6, 0.03, False),
    ("price", r"现价\s*[=≈:：]?\s*(\d+(?:\.\d+)?)", 0.05, 0.003, False),
    ("cost", r"均价\s*[=≈:：]?\s*(\d+(?:\.\d+)?)", 0.05, 0.003, False),
    ("dd", r"回撤\s*([+-]?\d+(?:\.\d+)?)\s*%", 1.0, 0.05, True),
]
_COMPILED = [(f, re.compile(p), at, rt, ab) for f, p, at, rt, ab in PATTERNS]


def build_evidence(s, item, pending=None, tech=None, holding=None):
    """从 state + 队列条目 + 日K + 持仓 构造证据表（缺的字段为 None）。"""
    pending = pending or {}
    tech = tech or {}
    s = s or {}
    total = float(s.get("cash") or 0) + sum(
        float(h.get("price") or 0) * float(h.get("shares") or 0)
        for h in (s.get("holdings") or []) if (h.get("shares") or 0) > 0)
    ev = {
        "delta": pending.get("delta"),
        "pct": tech.get("pct"),
        "ret20": tech.get("ret20"),
        "volRatio": None if tech.get("stale") else tech.get("volRatio"),
        "price": tech.get("last"),
        "cum": None, "weight": None, "cost": None, "dd": None,
        "posPct": round((total - float(s.get("cash") or 0)) / total * 100, 2) if total > 0 else None,
    }
    if holding and (holding.get("shares") or 0) > 0:
        px = ev["price"] or holding.get("price")
        cost = holding.get("cost")
        if px and cost:
            ev["cum"] = round((px / cost - 1) * 100, 2)
            ev["price"] = ev["price"] or px
        if cost:
            ev["cost"] = cost
        if px and total > 0:
            ev["weight"] = round(px * holding["shares"] / total * 100, 2)
        peak = holding.get("peak") or px
        if px and peak:
            ev["dd"] = round((px / peak - 1) * 100, 2)
    return ev


def check(note, ev):
    """逐项比对 note 数字与证据表。返回 dict(checked, mismatches, ok)。"""
    note = str(note or "")
    mism, checked, seen = [], 0, set()
    for field, rx, atol, rtol, use_abs in _COMPILED:
        actual = ev.get(field)
        if actual is None or isinstance(actual, bool):
            continue
        for m in rx.finditer(note):
            try:
                stated = float(m.group(1))
            except ValueError:
                continue
            checked += 1
            a = abs(actual) if use_abs else actual
            b = abs(stated) if use_abs else stated
            tol = max(atol, abs(a) * rtol)
            if abs(b - a) <= tol:
                continue
            key = (field, round(stated, 4))
            if key in seen:
                continue
            seen.add(key)
            mism.append({"field": field, "stated": stated, "actual": round(float(actual), 3),
                         "text": m.group(0)})
    return {"checked": checked, "mismatches": mism, "ok": not mism}


def brief(res):
    if not res["mismatches"]:
        return "数值核对 %d 项一致" % res["checked"]
    return "⚠ %d/%d 项数值不符：%s" % (
        len(res["mismatches"]), res["checked"],
        "；".join("%s 写 %s 实测 %s" % (x["field"], x["stated"], x["actual"])
                 for x in res["mismatches"][:4]))


def _main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="评审 note 数值落地校验（只读）")
    ap.add_argument("--snap", default=None, help="快照日期，如 2026-12-19；缺省读线上")
    ap.add_argument("--limit", type=int, default=30)
    a = ap.parse_args()
    sys.path.insert(0, os.path.join(ROOT, "multi-market"))
    sys.path.insert(0, ROOT)
    import _intraday as I
    states = {}
    for acc in ("us", "cn_conservative", "cn_aggressive"):
        if a.snap:
            p = os.path.join(ROOT, "snap", a.snap, "state_%s.json" % acc)
            try:
                states[acc] = json.load(open(p, encoding="utf-8"))
            except Exception:
                states[acc] = None
        else:
            st, s = I.call("/api/state?account=%s" % acc)
            states[acc] = s if st == 200 and isinstance(s, dict) else None
    bad = tot = 0
    for acc, s in states.items():
        if not s:
            continue
        hold = {(h.get("code") or "").lower(): h for h in (s.get("holdings") or [])
                if (h.get("shares") or 0) > 0}
        for r in (s.get("reviewLog") or [])[-a.limit:]:
            code = (r.get("code") or "").lower()
            try:
                tech = I._tech(r.get("code") or "")
            except Exception:
                tech = None
            ev = build_evidence(s, r, {"delta": (r.get("metrics") or {}).get("delta")},
                                tech, hold.get(code))
            res = check(r.get("note"), ev)
            tot += 1
            if not res["ok"]:
                bad += 1
                print("[%s] %s %s %s" % (acc, str(r.get("reviewedAt"))[:16], r.get("code"),
                                         brief(res)))
    print("合计 %d 条，%d 条有数值不符" % (tot, bad))


if __name__ == "__main__":
    _main()
