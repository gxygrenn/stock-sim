# -*- coding: utf-8 -*-
"""参数护栏（借鉴 HKUDS/Vibe-Trading Research Lab）：holdout 隔离 + 计划哈希 + 成本敏感性。

背景（2026-12-20）：`_apply_params.py` 自 12-17 起可自助改线上参数，但复盘做网格回测时
用的是「全部历史买入批次」——同一批样本既选参又验收，本质是样本内拟合，且没算成本压力。

协议（每次提案都跑一遍）：
  1) 以「单笔建仓 episode」为单位，按入场日升序：前 80% 训练段（选参用）、后 20% 留出段
     （holdout，≥3 笔才出结论，样本不够判 insufficient —— 只告警不拦）；
  2) 规则在**收盘 t 判定、下一交易日开盘成交**（next-bar，杜绝同日收盘价成交的前视偏差）；
     A股跌停开盘卖不出顺延到下一日；单日可卖量 ≤ 前 20 日均量 × 5%；触发只写进本脚本，
     不碰任何实盘数据；
  3) 候选参数 = 线上 config + changes；训练段与留出段各算「提案 − 基线」的 episode 收益差；
  4) 成本敏感性：费用 ×2 + 额外滑点 10bps 再跑一遍留出段，优势翻转即判 fail；
  5) 判定 pass 需同时满足：训练段改善 >0、留出段改善 >0、成本压力下留出段仍 >0；
     计划（changes 规范化 JSON）的 SHA-256 落报告，`_apply_params.py` 的同一次评估可复现。

用法：
  python _param_guard.py --propose changes.json      # changes.json 同 _apply_params.py
  python _param_guard.py --propose changes.json --no-save
shortcut: 只模拟「单笔建仓、中途无加仓」的 episode；只覆盖退出类参数
  （stopLossPct/takeProfitPct/takeProfitSellFrac/trailPct/trailArmPct），其余参数不改变模拟结果。
"""
import argparse
import hashlib
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "multi-market"))
sys.stdout.reconfigure(encoding="utf-8")

ACCOUNTS = ("us", "cn_conservative", "cn_aggressive")
HOLDOUT_FRAC = 0.2
MIN_HOLDOUT = 3
EXIT_KEYS = ("stopLossPct", "takeProfitPct", "takeProfitSellFrac",
             "trailPct", "trailArmPct")
VOL_CAP_FRAC = 0.05
STRESS = {"feeMult": 2.0, "slipBps": 10.0}

CN_COMM, CN_COMM_MIN, CN_STAMP, CN_TRANSFER, US_SELL = (
    0.00025, 5.0, 0.0005, 0.00001, 0.000023)
_KL_CACHE = {}


def _kline(code, n=180):
    key = (code, n)
    if key not in _KL_CACHE:
        try:
            import server
            _KL_CACHE[key] = list(server.fetch_kline(code, n) or [])
        except Exception:
            _KL_CACHE[key] = []
    return _KL_CACHE[key]


def _fee(account, amount, side, mult=1.0):
    if amount <= 0:
        return 0.0
    if account == "us":
        return (amount * US_SELL if side == "sell" else 0.0) * mult
    a = max(amount * CN_COMM, CN_COMM_MIN) + amount * CN_TRANSFER
    if side == "sell":
        a += amount * CN_STAMP
    return a * mult


def limit_pct(code):
    """A股涨跌停幅度（%）；美股返回 None。创业板/科创板 20%，北交所 30%，其余 10%。"""
    c = (code or "").lower()
    if c.startswith("us"):
        return None
    if c.startswith(("sz300", "sz301", "sh688", "sh689")):
        return 20.0
    if c.startswith(("bj", "sz8", "sz920", "sh920")):
        return 30.0
    return 10.0


def episodes_of(trades, account):
    """单笔建仓 episode：空仓首笔买入 → 清仓；中途有加仓的标 clean=False 剔除。

    返回按入场日升序的 list[dict(account, code, name, entryDate, entryPrice, shares)]。
    """
    pos, out = {}, []
    for t in sorted(trades or [], key=lambda x: str(x.get("time") or "")):
        c = (t.get("code") or "").lower()
        q = int(t.get("qty") or 0)
        p = float(t.get("price") or 0)
        d = str(t.get("time") or "")[:10]
        if q <= 0 or p <= 0:
            continue
        if t.get("side") == "买入":
            cur = pos.get(c)
            if cur is None:
                pos[c] = {"account": account, "code": c, "name": t.get("name") or "",
                          "entryDate": d, "entryPrice": p, "shares": q, "origShares": q,
                          "clean": True}
            else:
                cur["shares"] += q
                cur["clean"] = False          # 中途加仓：成本路径复杂，剔除
        else:
            cur = pos.get(c)
            if cur is None:
                continue
            cur["shares"] -= min(q, cur["shares"])
            if cur["shares"] <= 0:
                if cur.get("clean"):
                    out.append({"account": account, "code": c, "name": cur["name"],
                                "entryDate": cur["entryDate"], "entryPrice": cur["entryPrice"],
                                "shares": cur["origShares"]})
                del pos[c]
    out.sort(key=lambda e: (e["entryDate"], e["code"]))
    return out


def simulate(ep, bars, cfg, cost=None):
    """把 episode 按退出规则重放：收盘判定 → 下一开盘成交（含涨跌停/量能约束）。

    返回 dict(ret=净收益率%, exitDate, reason) 或 None（无可用行情）。
    """
    cost = cost or {}
    fm = float(cost.get("feeMult", 1.0))
    slip = float(cost.get("slipBps", 0.0)) / 10000.0
    bars = sorted([b for b in (bars or []) if b and b[0] and b[0] > ep["entryDate"]],
                  key=lambda b: b[0])
    if len(bars) < 2:
        return None
    acc = ep["account"]
    px0, sh0 = float(ep["entryPrice"]), int(ep["shares"])
    sl = float(cfg.get("stopLossPct") or -999)
    tp = float(cfg.get("takeProfitPct") or 999)
    frac = min(max(float(cfg.get("takeProfitSellFrac") or 1.0), 0.0), 1.0)
    trail = float(cfg.get("trailPct") or 999)
    arm = float(cfg.get("trailArmPct") or 0.0)
    lim = limit_pct(ep["code"])

    total_cost = px0 * sh0 + _fee(acc, px0 * sh0, "buy", fm)
    remaining, proceeds = sh0, 0.0
    peak, armed, tp_done = px0, (arm <= 0), False
    pending, pending_reason = 0, ""

    def _sell(qty, raw_price):
        nonlocal remaining, proceeds
        qty = int(min(qty, remaining))
        if qty <= 0:
            return 0
        fill = raw_price * (1 - slip)
        proceeds += fill * qty - _fee(acc, fill * qty, "sell", fm)
        remaining -= qty
        return qty

    for i, b in enumerate(bars):
        d, o, c, h, lo, vol = b[0], float(b[1]), float(b[2]), float(b[3]), float(b[4]), float(b[5])
        if pending > 0 and remaining > 0:
            prev_close = float(bars[i - 1][2]) if i > 0 else o
            locked = (lim is not None and prev_close > 0 and
                      o <= prev_close * (1 - lim / 100.0) + 0.005)   # 跌停开盘卖不出
            if not locked:
                avg20 = [float(x[5]) for x in bars[max(0, i - 20):i]]
                avg20 = sum(avg20) / len(avg20) if avg20 else 0.0
                cap = int(avg20 * VOL_CAP_FRAC) if avg20 > 0 else pending
                q = _sell(min(pending, cap) if cap > 0 else 0, o)
                pending -= q
        if remaining <= 0:
            return {"ret": round((proceeds / total_cost - 1) * 100, 3),
                    "exitDate": d, "reason": pending_reason}
        # ---- 收盘判定（下一根 bar 开盘执行）----
        pnl = (c / px0 - 1) * 100
        peak = max(peak, c)
        if (peak / px0 - 1) * 100 >= arm:
            armed = True
        last = i == len(bars) - 1
        reason = ""
        if pnl <= sl:
            pending, reason = remaining, "stop"
        elif (not tp_done) and pnl >= tp and frac > 0:
            pending = int(remaining * frac) if frac < 1 else remaining
            pending = max(pending, 1) if pending <= 0 and remaining > 0 else pending
            tp_done, reason = True, "takeProfit"
        elif armed and pnl > 0 and c <= peak * (1 - trail / 100.0):
            pending, reason = remaining, "trail"
        if reason:
            pending_reason = reason
        if last and remaining > 0:
            # 末根 bar 的判定无法等下一开盘：按收盘价了结（同 bar 平仓，仅作 mark-to-market）
            _sell(remaining, c)
            return {"ret": round((proceeds / total_cost - 1) * 100, 3),
                    "exitDate": d, "reason": pending_reason or "eod"}
    return {"ret": round((proceeds / total_cost - 1) * 100, 3),
            "exitDate": bars[-1][0], "reason": pending_reason or "eod"}


def _plan_sha(accs, changes):
    canon = {a: {k: changes[a][k] for k in sorted(changes[a])} for a in sorted(accs)}
    raw = json.dumps(canon, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _mean(xs):
    return (sum(xs) / len(xs)) if xs else None


def evaluate(changes, states=None, klines=None, accounts=None, verbose=False):
    """对 changes（同 _apply_params 输入）跑 holdout + 成本压力评估，返回报告 dict。

    states: {account: state}，缺省用 _intraday.call GET /api/state（只读）。
    klines: callable(code, n)->bars，缺省 server.fetch_kline。
    """
    changes = {k: v for k, v in (changes or {}).items() if not k.startswith("_")}
    accs = [a for a in (accounts or ACCOUNTS) if a in changes and isinstance(changes[a], dict)]
    report = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "planSha256": _plan_sha(accs, changes) if accs else "",
              "holdoutFrac": HOLDOUT_FRAC, "minHoldout": MIN_HOLDOUT, "stress": STRESS,
              "accounts": {}, "verdict": "insufficient", "reason": ""}
    if not accs:
        report["reason"] = "changes 里没有可识别的账户键"
        return report
    get_kl = klines or _kline
    if states is None:
        import _intraday as I
        states = {}
        for a in accs:
            st, s = I.call("/api/state?account=%s" % a)
            states[a] = s if (st == 200 and isinstance(s, dict)) else None
    deltas_train, deltas_hold, deltas_stress = [], [], []
    for a in accs:
        s = states.get(a)
        if not s:
            report["accounts"][a] = {"error": "state_unavailable"}
            continue
        cfg0 = dict(s.get("config") or {})
        cfg1 = dict(cfg0)
        cfg1.update(changes[a])
        eps = episodes_of(s.get("trades"), a)
        rec = {"episodes": len(eps), "train": 0, "holdout": 0, "rows": []}
        if len(eps) >= MIN_HOLDOUT + 1:
            n_tr = max(1, int(round(len(eps) * (1 - HOLDOUT_FRAC))))
            if len(eps) - n_tr < MIN_HOLDOUT:
                n_tr = len(eps) - MIN_HOLDOUT
            rec["cutoff"] = eps[n_tr]["entryDate"] if n_tr < len(eps) else None
            for i, ep in enumerate(eps):
                seg = "train" if i < n_tr else "holdout"
                bars = get_kl(ep["code"], 180)
                b = simulate(ep, bars, cfg0)
                p = simulate(ep, bars, cfg1)
                row = {"code": ep["code"], "entryDate": ep["entryDate"], "seg": seg,
                       "base": b["ret"] if b else None, "prop": p["ret"] if p else None}
                if b and p:
                    row["delta"] = round(p["ret"] - b["ret"], 3)
                    rec[seg] += 1
                    (deltas_train if seg == "train" else deltas_hold).append(row["delta"])
                    if seg == "holdout":
                        sb = simulate(ep, bars, cfg0, STRESS)
                        sp = simulate(ep, bars, cfg1, STRESS)
                        if sb and sp:
                            row["stressDelta"] = round(sp["ret"] - sb["ret"], 3)
                            deltas_stress.append(row["stressDelta"])
                rec["rows"].append(row)
        report["accounts"][a] = rec
    report["trainMeanDelta"] = round(_mean(deltas_train), 3) if deltas_train else None
    report["holdoutMeanDelta"] = round(_mean(deltas_hold), 3) if deltas_hold else None
    report["stressHoldoutMeanDelta"] = round(_mean(deltas_stress), 3) if deltas_stress else None
    report["trainN"], report["holdoutN"] = len(deltas_train), len(deltas_hold)

    if len(deltas_hold) < MIN_HOLDOUT:
        report["verdict"] = "insufficient"
        report["reason"] = "留出段有效样本 %d < %d，只告警不拦" % (len(deltas_hold), MIN_HOLDOUT)
    elif (report["trainMeanDelta"] or 0) > 0 and report["holdoutMeanDelta"] > 0 \
            and (report["stressHoldoutMeanDelta"] or 0) > 0:
        report["verdict"] = "pass"
        report["reason"] = "训练/留出/成本压力三段均改善"
    else:
        report["verdict"] = "fail"
        bad = []
        if (report["trainMeanDelta"] or 0) <= 0:
            bad.append("训练段未改善")
        if report["holdoutMeanDelta"] <= 0:
            bad.append("留出段未改善")
        if (report["stressHoldoutMeanDelta"] or 0) <= 0:
            bad.append("成本压力下留出段优势翻转")
        report["reason"] = "；".join(bad)
    return report


def brief(r):
    return ("护栏 verdict=%s｜训练Δ%+.3fpp(n=%d)｜留出Δ%+.3fpp(n=%d)｜成本压力留出Δ%+.3fpp｜%s｜sha=%s"
            % (r.get("verdict"), r.get("trainMeanDelta") or 0, r.get("trainN") or 0,
               r.get("holdoutMeanDelta") or 0, r.get("holdoutN") or 0,
               r.get("stressHoldoutMeanDelta") or 0, r.get("reason") or "", (r.get("planSha256") or "")[:12]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--propose", default=None, help="changes.json，同 _apply_params.py")
    ap.add_argument("--no-save", action="store_true")
    ap.add_argument("--json", default=None)
    args = ap.parse_args()
    if not args.propose:
        ap.print_help()
        return 0
    ch = json.load(open(args.propose, encoding="utf-8"))
    rep = evaluate(ch)
    print(brief(rep))
    for a, rec in rep["accounts"].items():
        print("  [%s] episodes=%s 训练=%s 留出=%s cutoff=%s" % (
            a, rec.get("episodes"), rec.get("train"), rec.get("holdout"), rec.get("cutoff") or "-"))
        for row in rec.get("rows") or []:
            if row.get("prop") is None:
                print("    %-10s %s %-7s 行情缺失（跳过）" % (row["code"], row["entryDate"], row["seg"]))
            else:
                print("    %-10s %s %-7s 基线%+6.2f%% 提案%+6.2f%% Δ%+6.2fpp%s" % (
                    row["code"], row["entryDate"], row["seg"], row["base"], row["prop"], row["delta"],
                    ("  压力Δ%+.2fpp" % row["stressDelta"]) if "stressDelta" in row else ""))
    if not args.no_save:
        d = os.path.join(ROOT, "snap", "param_guard")
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, "%s-%s.json" % (time.strftime("%Y%m%d-%H%M%S"), rep["planSha256"][:8]))
        with open(path, "w", encoding="utf-8") as fp:
            json.dump(rep, fp, ensure_ascii=False, indent=1)
        print("报告已写入", os.path.relpath(path, ROOT))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fp:
            json.dump(rep, fp, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
