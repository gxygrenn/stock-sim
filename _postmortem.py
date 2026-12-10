# -*- coding: utf-8 -*-
"""信号四分类归因（2026-12-10 新增）。

借鉴 tradermonty/claude-trading-skills 的 signal-postmortem：把每条评审按
「预测方向 vs 实际收益」分成 TRUE_POSITIVE / FALSE_POSITIVE / MISSED_OPPORTUNITY /
REGIME_MISMATCH / NEUTRAL，再按规则标记聚合，反推哪些 R 规则在误杀、哪些在放水。

为什么需要：现有收盘复盘只统计「被否之后涨了」（等于只算 MISSED_OPPORTUNITY），
**批错的代价从来没有被量化过**——R24/R19 拦下的票如果本来就会跌，拦截是对的；
如果 70% 会涨，那门槛就定错了。四分类把两边都摆出来。

口径（照搬原 skill 的判定树，按本项目改写）：
  1. 没成交（HOLD，或 BUY/SELL 批了但 fillPrice 为空）→ ret5 >= +2% 记 MISSED_OPPORTUNITY，
     否则 SKIPPED（不进统计）。
  2. 成交了 → 若持有期内大盘 regime 变了、且方向做反、且亏损 >2% → REGIME_MISMATCH。
  3. |ret5| < 0.5% → NEUTRAL，不计入分子分母。
  4. 符号与预测方向一致 → TRUE_POSITIVE，否则 FALSE_POSITIVE（|ret|<=2% 记 MILD，更差记 SEVERE）。
  5d 收益用「信号日之后第 5~9 个交易日内第一个可用收盘价」，20d 作补充证据、不参与分类。
  权重反馈要求样本 >= 20 笔（原 skill 的 min_sample_threshold）。

纪律：只读。不调用 /api/reset、/api/config、/api/trade，不改服务端代码与任何参数。
"""
import argparse
import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _intraday as I
import _risk

ACCOUNTS = ["cn_conservative", "cn_aggressive"]
MIN_SAMPLE = 20
NEUTRAL_BAND = 0.5
MISSED_MIN = 2.0
REGIME_LOSS = 2.0
REGIME_INDEX = "sh000001"


def _regime_series(code=REGIME_INDEX, n=250):
    """用上证日K自算 regime 标签序列：{date: (label, ret20, above_ma20)}。

    原 skill 用 VIX + breadth 判定 RISK_ON/RISK_OFF；本项目没有这两个数据源，
    改用指数自身结构近似，属于**降级替代**，标签只用于 REGIME_MISMATCH 归因。
    """
    bars = _risk._kline(code, n)
    out = {}
    c = [b[2] for b in bars]
    for i in range(len(bars)):
        if i < 21:
            continue
        ma20 = sum(c[i - 19:i + 1]) / 20.0
        ret20 = (c[i] / c[i - 20] - 1) * 100
        above = c[i] > ma20
        if above and ret20 > 0:
            lab = "RISK_ON"
        elif (not above) and ret20 < -5:
            lab = "RISK_OFF"
        else:
            lab = "TRANSITION"
        out[bars[i][0]] = (lab, round(ret20, 2), above)
    return out


def _fwd_return(bars, idx, entry, offset):
    """信号日之后第 offset~offset+4 个交易日内第一个可用收盘价算收益。"""
    for k in range(offset, offset + 5):
        j = idx + k
        if 0 <= j < len(bars):
            return (bars[j][2] / entry - 1) * 100, bars[j][0]
    return None, None


def _rule_tags(rec):
    """归一化成 R 编号（R1/R8/R24…），避免 note 全文把样本切碎。"""
    raw = rec.get("rules")
    if not (isinstance(raw, list) and raw):
        raw = re.findall(r"【(R\d+[^】]*)】", rec.get("note") or "")
    nums = set()
    for t in raw:
        for m in re.findall(r"R(\d+)", str(t)):
            nums.add(int(m))
    if not nums:
        return ["无标记"]
    return ["R%d" % n for n in sorted(nums)]


def classify(rec, bars, regime):
    """返回 (category, detail) 或 (None, reason) 表示跳过。"""
    code = rec.get("code") or ""
    verdict = (rec.get("verdict") or "").upper()
    sdate = str(rec.get("reviewedAt") or "")[:10]
    entry = rec.get("priceAtReview")
    if not sdate or len(sdate) < 10:
        return None, "缺评审时间"
    if not isinstance(entry, (int, float)) or isinstance(entry, bool) or entry != entry or entry <= 0:
        return None, "缺 priceAtReview"
    if not bars:
        return None, "日K取不到"

    idx = None
    for i, b in enumerate(bars):
        if b[0] == sdate:
            idx = i
            break
    if idx is None:
        for i, b in enumerate(bars):
            if b[0] > sdate:
                idx = i
                break
    if idx is None:
        return None, "信号日之后无日K"

    ret5, exit_date = _fwd_return(bars, idx, entry, 5)
    if ret5 is None:
        return None, "未满 5 个交易日"
    ret20, _ = _fwd_return(bars, idx, entry, 20)

    predicted = {"BUY": "LONG", "SELL": "SHORT"}.get(verdict)
    filled = rec.get("fillPrice") is not None
    taken = predicted is not None and filled

    base = {
        "code": code, "name": rec.get("name"), "verdict": verdict,
        "signal_date": sdate, "entry": round(entry, 3),
        "exit_date": exit_date, "ret5": round(ret5, 2),
        "ret20": round(ret20, 2) if ret20 is not None else None,
        "filled": filled, "taken": taken,
        "rules": _rule_tags(rec),
        "confidence": rec.get("confidence"),
        "delta": (rec.get("metrics") or {}).get("delta"),
        "regime_at_signal": (regime.get(sdate) or (None,))[0],
        "regime_at_exit": (regime.get(exit_date) or (None,))[0],
    }

    if not taken:
        # 未成交也要留痕：只有把「没买的票后来涨了多少」和「没买的票总数」一起统计，
        # 才能算出误杀率——这正是校准 R1/R24 门槛所需的分母。
        sub = "approved_not_filled" if (predicted and not filled) else "hold"
        base.update({"outcome_category": ("MISSED_OPPORTUNITY" if ret5 >= MISSED_MIN
                                          else "NOT_TAKEN"), "sub": sub})
        return base, None

    directional = ret5 if predicted == "LONG" else -ret5

    if (base["regime_at_signal"] and base["regime_at_exit"]
            and base["regime_at_signal"] != base["regime_at_exit"]
            and directional < 0 and abs(directional) > REGIME_LOSS):
        base.update({"outcome_category": "REGIME_MISMATCH"})
        return base, None
    if abs(directional) < NEUTRAL_BAND:
        base.update({"outcome_category": "NEUTRAL"})
        return base, None
    if directional > 0:
        base.update({"outcome_category": "TRUE_POSITIVE"})
    else:
        sev = "MILD" if abs(directional) <= 2.0 else "SEVERE"
        base.update({"outcome_category": "FALSE_POSITIVE", "severity": sev})
    return base, None


def _agg(rows, keyfn):
    g = {}
    for r in rows:
        g.setdefault(keyfn(r), []).append(r)
    out = []
    for k, rs in g.items():
        tp = sum(1 for r in rs if r["outcome_category"] == "TRUE_POSITIVE")
        fp = sum(1 for r in rs if r["outcome_category"] == "FALSE_POSITIVE")
        rm = sum(1 for r in rs if r["outcome_category"] == "REGIME_MISMATCH")
        nt = sum(1 for r in rs if r["outcome_category"] == "NEUTRAL")
        mo = sum(1 for r in rs if r["outcome_category"] == "MISSED_OPPORTUNITY")
        ntk = sum(1 for r in rs if r["outcome_category"] == "NOT_TAKEN")
        n = tp + fp
        taken = [r["ret5"] for r in rs if r["taken"]]
        hold_n = mo + ntk
        out.append({
            "key": k, "n_taken": n, "tp": tp, "fp": fp, "regime_mismatch": rm,
            "neutral": nt, "missed": mo, "not_taken": ntk,
            "hold_total": hold_n,
            "missed_rate": round(mo / hold_n * 100, 1) if hold_n else None,
            "accuracy": round(tp / n * 100, 1) if n else None,
            "false_positive_rate": round(fp / n * 100, 1) if n else None,
            "mean_ret5_taken": round(sum(taken) / len(taken), 2) if taken else None,
            "sample_ok": n >= MIN_SAMPLE,
            "hold_sample_ok": hold_n >= MIN_SAMPLE,
        })
    return sorted(out, key=lambda x: (-(x["hold_total"] or 0), -(x["n_taken"] or 0)))


def _weight_feedback(groups):
    """两侧独立给建议：放行侧看假阳性率，拦截侧看误杀率。"""
    fb = []
    for g in groups:
        notes, action = [], "维持"
        if g["sample_ok"]:
            fpr = g["false_positive_rate"]
            if fpr is not None and fpr >= 40:
                action = "建议收紧"
                notes.append("放行侧假阳性率 %.1f%%（>=40%%，样本 %d）"
                             % (fpr, g["n_taken"]))
            elif fpr is not None and fpr <= 20:
                notes.append("放行侧假阳性率 %.1f%%（样本 %d），放行质量好"
                             % (fpr, g["n_taken"]))
        else:
            notes.append("放行侧样本 %d < %d，不评假阳性" % (g["n_taken"], MIN_SAMPLE))
        if g["hold_sample_ok"]:
            mr = g["missed_rate"]
            if mr is not None and mr >= 60:
                action = "建议放宽"
                notes.append("拦截侧误杀率 %.1f%%（>=60%%，样本 %d），门槛可能过严"
                             % (mr, g["hold_total"]))
            elif mr is not None and mr <= 20:
                notes.append("拦截侧误杀率 %.1f%%（样本 %d），拦截有效"
                             % (mr, g["hold_total"]))
        else:
            notes.append("拦截侧样本 %d < %d，不评误杀率" % (g["hold_total"], MIN_SAMPLE))
        fb.append({"key": g["key"], "sample_size": g["n_taken"],
                   "hold_sample": g["hold_total"], "action": action,
                   "reason": "；".join(notes)})
    return fb


def run(accounts):
    regime = _regime_series()
    result = {"generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
              "accounts": {}, "skipped": {}}
    for acc in accounts:
        s = _risk._state(acc)
        if not s:
            result["skipped"][acc] = "取数失败"
            continue
        rows, skipped = [], {}
        kcache = {}
        for rec in (s.get("reviewLog") or []):
            code = rec.get("code") or ""
            if code not in kcache:
                kcache[code] = _risk._kline(code, 250)
            row, why = classify(rec, kcache[code], regime)
            if row:
                rows.append(row)
            else:
                skipped[why] = skipped.get(why, 0) + 1
        result["accounts"][acc] = {
            "records_total": len(s.get("reviewLog") or []),
            "evaluated": len(rows),
            "skipped": skipped,
            "by_rule": _agg(rows, lambda r: " / ".join(r["rules"])),
            "by_verdict": _agg(rows, lambda r: r["verdict"] or "未知"),
            "by_month": _agg(rows, lambda r: r["signal_date"][:7]),
            "rows": rows,
        }
        result["accounts"][acc]["weight_feedback"] = _weight_feedback(
            result["accounts"][acc]["by_rule"])
    return result


def _print(res):
    for acc, d in res["accounts"].items():
        print("=== %s：评审记录 %d 条 → 可归因 %d 条" % (acc, d["records_total"], d["evaluated"]))
        if d["skipped"]:
            print("  跳过：%s" % "、".join("%s×%d" % (k, v) for k, v in d["skipped"].items()))
        rows = d["rows"]
        tp = sum(1 for r in rows if r["outcome_category"] == "TRUE_POSITIVE")
        fp = sum(1 for r in rows if r["outcome_category"] == "FALSE_POSITIVE")
        rm = sum(1 for r in rows if r["outcome_category"] == "REGIME_MISMATCH")
        nt = sum(1 for r in rows if r["outcome_category"] == "NEUTRAL")
        mo = sum(1 for r in rows if r["outcome_category"] == "MISSED_OPPORTUNITY")
        ntk = sum(1 for r in rows if r["outcome_category"] == "NOT_TAKEN")
        unfilled = sum(1 for r in rows if r.get("sub") == "approved_not_filled")
        print("  TP %d｜FP %d｜REGIME_MISMATCH %d｜NEUTRAL %d｜MISSED %d｜NOT_TAKEN %d（已批未成交 %d）"
              % (tp, fp, rm, nt, mo, ntk, unfilled))
        n = tp + fp
        if n:
            print("  放行侧准确率 %.1f%%（样本 %d，%s）"
                  % (tp / n * 100, n, "达门槛" if n >= MIN_SAMPLE else "样本不足"))
        if mo + ntk:
            print("  拦截侧误杀率 %.1f%%（%d/%d 未成交的票 5 日后涨超 +%.0f%%）"
                  % (mo / (mo + ntk) * 100, mo, mo + ntk, MISSED_MIN))
        print("  --- 按规则（R 编号）---")
        for g in d["by_rule"][:14]:
            print("    %-10s 放行 %-3s 准确率 %-7s 假阳性 %-7s｜拦截 %-4s 误杀率 %-7s %s"
                  % (g["key"][:10], g["n_taken"],
                     ("%.1f%%" % g["accuracy"]) if g["accuracy"] is not None else "-",
                     ("%.1f%%" % g["false_positive_rate"]) if g["false_positive_rate"] is not None else "-",
                     g["hold_total"],
                     ("%.1f%%" % g["missed_rate"]) if g["missed_rate"] is not None else "-",
                     "" if (g["sample_ok"] or g["hold_sample_ok"]) else "(两侧样本均<%d)" % MIN_SAMPLE))
        print("  --- 权重反馈 ---")
        for f in d["weight_feedback"][:14]:
            print("    %-10s %s：%s" % (f["key"][:10], f["action"], f["reason"]))


def main():
    ap = argparse.ArgumentParser(description="信号四分类归因（只读）")
    ap.add_argument("--accounts", default=",".join(ACCOUNTS))
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--save", action="store_true", help="写入 reports/ 目录")
    a = ap.parse_args()
    accs = [x.strip() for x in a.accounts.split(",") if x.strip()]
    res = run(accs)
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        _print(res)
    if a.save:
        d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "reports")
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, "postmortem_%s.json"
                         % datetime.date.today().isoformat())
        with open(p, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=1)
        print("\n已保存：%s" % p)


if __name__ == "__main__":
    main()
