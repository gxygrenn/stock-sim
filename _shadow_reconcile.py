# -*- coding: utf-8 -*-
"""影子对账（Shadow Account / reconcile，借鉴 HKUDS/Vibe-Trading 的 paper_trade_reconcile + Shadow）。

回答三个此前散落在复盘里的问题（只读，不改任何线上数据）：
  1) 账实相符吗？ 用 trades 逐笔重放现金（amount、fee 均取成交记录）与 state.cash 对账；
     再验恒等式：总资产 = initCapital + realized + (持仓市值 − 持仓成本市值)。
  2) 评审 → 成交的缺口在哪？ reviewLog 里 verdict≠HOLD 的条目分成：已成交 / 已批准未成交（挂起）
     / 批准后被服务端拒绝（expiredReviews.state=rejected）/ 未入队。
  3) 提交的 verdict 与落库的 verdict 一致吗？ `_intraday.py --review` 2026-12-20 起把每次提交
     追加到 `_review_submitted.jsonl`；这里与 reviewLog 逐条比对，检出「提交 SELL 落库 HOLD」类偏差。

用法：
  python _shadow_reconcile.py [--days 1] [--snap 2026-12-19] [--json]
  --snap 用本地快照离线对账；缺省读线上 state（GET /api/state，只读）。
退出码: 0=账实与提交均无异常；1=有账户账实超差或提交/落库 verdict 不一致。
shortcut: 提交留痕自 2026-12-20 起才有，之前轮回只能核 1)/2)；容差 = max(10元, 总资产×0.05%)。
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
SUBMIT_LOG = os.path.join(ROOT, "_review_submitted.jsonl")


def accounting(s):
    """现金重放 + 总资产恒等式。返回 dict(ok, cashDiff, idDiff, tol, ...)。"""
    tr = sorted(s.get("trades") or [], key=lambda x: str(x.get("time") or ""))
    cash = float(s.get("initCapital") or 0)
    no_fee = 0
    for t in tr:
        amt = float(t.get("amount") or ((t.get("price") or 0) * (t.get("qty") or 0)))
        if "fee" not in t:
            no_fee += 1
        f = float(t.get("fee") or 0)
        if t.get("side") == "买入":
            cash -= amt + f
        else:
            cash += amt - f
    hs = [h for h in (s.get("holdings") or []) if (h.get("shares") or 0) > 0]
    mv = sum(float(h.get("price") or 0) * int(h.get("shares") or 0) for h in hs)
    cost_mv = sum(float(h.get("cost") or 0) * int(h.get("shares") or 0) for h in hs)
    state_cash = float(s.get("cash") or 0)
    total = state_cash + mv
    ident = float(s.get("initCapital") or 0) + float(s.get("realized") or 0) + (mv - cost_mv)
    tol = max(10.0, abs(total) * 0.0005)
    cash_diff = round(cash - state_cash, 2)
    id_diff = round(ident - total, 2)
    return {"ok": abs(cash_diff) <= tol and abs(id_diff) <= tol,
            "cashDiff": cash_diff, "idDiff": id_diff, "tol": round(tol, 2),
            "total": round(total, 2), "stateCash": round(state_cash, 2),
            "replayedCash": round(cash, 2), "trades": len(tr), "noFeeTrades": no_fee,
            "holdings": len(hs)}


def review_gaps(s, since=None, today=None):
    """评审结论 → 成交的缺口分类（since 为 YYYY-MM-DD，含当日）。"""
    today = today or datetime.date.today().strftime("%Y-%m-%d")
    since = since or today
    rl = [r for r in (s.get("reviewLog") or []) if str(r.get("reviewedAt") or "")[:10] >= since]
    out = {"since": since, "total": len(rl), "hold": 0, "filled": 0, "stuck": [], "rejected": [],
           "unfilled": [], "byVerdict": {}}
    for r in rl:
        v = str(r.get("verdict") or "").upper()
        out["byVerdict"][v] = out["byVerdict"].get(v, 0) + 1
        if v == "HOLD":
            out["hold"] += 1
            continue
        oc = str(r.get("outcome") or "")
        filled = r.get("fillPrice") not in (None, "", 0) or ("已卖出" in oc) or ("已买入" in oc)
        if filled:
            out["filled"] += 1
        elif r.get("queued") and not filled:
            out["stuck"].append({"code": r.get("code"), "name": r.get("name"), "verdict": v,
                                 "outcome": oc, "at": r.get("reviewedAt")})
        elif r.get("queued") is False:
            out["unfilled"].append({"code": r.get("code"), "name": r.get("name"), "verdict": v,
                                    "outcome": oc})
    for x in (s.get("expiredReviews") or []):
        if str(x.get("time") or "")[:10] >= since and x.get("state") == "rejected":
            out["rejected"].append({"code": x.get("code"), "name": x.get("name"),
                                    "direction": x.get("direction"), "why": x.get("why"),
                                    "time": x.get("time")})
    return out


def reconcile_submitted(rows, review_log):
    """提交留痕 vs 落库 reviewLog。rows: 该账户窗口内的 _review_submitted 行。"""
    mism, missing, matched = [], [], 0
    for row in rows:
        if not row.get("ok"):
            continue
        code = (row.get("code") or "").lower()
        at = str(row.get("time") or "")
        cid, request_hash = row.get("candidateId"), row.get("requestHash")
        if cid:
            cand = [r for r in (review_log or []) if r.get("candidateId") == cid
                    and (not request_hash or r.get("requestHash") == request_hash)]
        else:
            cand = [r for r in (review_log or []) if not r.get("candidateId")
                    and (r.get("code") or "").lower() == code
                    and str(r.get("reviewedAt") or "") >= at]
        if not cand:
            missing.append({"code": code, "verdict": row.get("verdict"), "time": at})
            continue
        rec = min(cand, key=lambda r: str(r.get("reviewedAt") or ""))
        if str(rec.get("verdict") or "").upper() != str(row.get("verdict") or "").upper():
            mism.append({"code": code, "submitted": row.get("verdict"),
                         "landed": rec.get("verdict"), "time": at,
                         "reviewedAt": rec.get("reviewedAt")})
        else:
            matched += 1
    return {"matched": matched, "mismatch": mism, "missing": missing}


def load_submitted(since=None, path=None):
    path = path or SUBMIT_LOG
    rows = []
    try:
        with open(path, encoding="utf-8") as fp:
            for line in fp:
                try:
                    r = json.loads(line)
                except Exception:
                    continue
                if since and str(r.get("time") or "")[:10] < since:
                    continue
                rows.append(r)
    except FileNotFoundError:
        pass
    return rows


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
    import _intraday as I
    out = {}
    for acc in ACCOUNTS:
        st, s = I.call("/api/state?account=%s" % acc)
        out[acc] = s if (st == 200 and isinstance(s, dict)) else None
    return out


def run(states, days=1, today=None, submitted_rows=None, submit_log=None):
    today = today or datetime.date.today().strftime("%Y-%m-%d")
    since = (datetime.date.fromisoformat(today) - datetime.timedelta(days=max(0, days - 1))).isoformat()
    rows = submitted_rows if submitted_rows is not None else load_submitted(since, submit_log)
    rep = {"since": since, "today": today, "accounts": {}, "ok": True}
    for acc in ACCOUNTS:
        s = states.get(acc)
        if not s:
            rep["accounts"][acc] = {"error": "state_unavailable"}
            rep["ok"] = False
            continue
        acct = accounting(s)
        gaps = review_gaps(s, since=since, today=today)
        sub = reconcile_submitted([r for r in rows if r.get("account") == acc], s.get("reviewLog"))
        if not acct["ok"] or sub["mismatch"] or sub["missing"]:
            rep["ok"] = False
        rep["accounts"][acc] = {"accounting": acct, "gaps": gaps, "submitted": sub}
    return rep


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=1)
    ap.add_argument("--snap", default=None)
    ap.add_argument("--today", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    rep = run(fetch_states(args.snap), days=args.days, today=args.today)
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
        return 0 if rep["ok"] else 1
    print("影子对账 窗口 %s ~ %s" % (rep["since"], rep["today"]))
    for acc, r in rep["accounts"].items():
        if r.get("error"):
            print("[%s] 取数失败: %s" % (acc, r["error"]))
            continue
        a, g, sub = r["accounting"], r["gaps"], r["submitted"]
        print("[%s] 账实 %s：现金重放差%+.2f｜恒等式差%+.2f（容差%.0f）｜总资产%.0f｜成交%d笔｜无fee旧记录%d" % (
            acc, "OK" if a["ok"] else "超差", a["cashDiff"], a["idDiff"], a["tol"], a["total"],
            a["trades"], a["noFeeTrades"]))
        print("       评审%d条（HOLD %d｜成交 %d｜挂起 %d｜被拒 %d｜未入队 %d）%s%s" % (
            g["total"], g["hold"], g["filled"], len(g["stuck"]), len(g["rejected"]), len(g["unfilled"]),
            ("｜挂起:" + "、".join("%s%s" % (x["name"], x["verdict"]) for x in g["stuck"][:4])) if g["stuck"] else "",
            ("｜被拒:" + "、".join("%s(%s)" % (x["name"], str(x["why"])[:24]) for x in g["rejected"][:4])) if g["rejected"] else ""))
        print("       提交对账：一致 %d%s%s" % (
            sub["matched"],
            ("｜⚠提交与落库不一致:" + "、".join("%s 提交%s→落库%s" % (x["code"], x["submitted"], x["landed"])
                                                for x in sub["mismatch"])) if sub["mismatch"] else "",
            ("｜未在reviewLog找到:" + "、".join(x["code"] for x in sub["missing"])) if sub["missing"] else ""))
    print("结论:", "OK" if rep["ok"] else "存在超差/偏差，见上方明细")
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
