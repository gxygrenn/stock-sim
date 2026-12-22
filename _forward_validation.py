# -*- coding: utf-8 -*-
"""预先固定的买入闸门样本外观察；只读评估，不写服务端或改变策略。

检查：python _forward_validation.py [--kline snap/kline_cache.json] [--benchmark index_bars.json]
日K需包含标的和对应基准（sh000001/usINX）；同一标的的开盘和收盘须采用一致复权口径。
基准日期应覆盖窗口中全部市场交易日；--as-of 为排他截止日。
按下一市场交易日开盘至第 5 个交易日收盘计算假设收益，不等同于组合回测。
"""
import argparse
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
import hashlib
import inspect
import json
import math
from pathlib import Path
from statistics import mean

import _audit_chain

ROOT = Path(__file__).resolve().parent
LOG = ROOT / "snap" / "forward_validation.jsonl"
BJT = timezone(timedelta(hours=8))
START = "2026-12-21"
STUDY = "buy-gate-forward-v1"
HORIZON = 5
MIN_PER_GROUP = 30
SLIPPAGE = 0.001  # 每边 10 bps；假设，不是已实现滑点
NOTIONAL = 10000.0  # 本币固定名义金额；不模拟仓位、整手或资金再配置
ACCOUNTS = {"us": "usINX", "cn_conservative": "sh000001", "cn_aggressive": "sh000001"}
RULES = frozenset(("R35", "R41", "R24", "R19", "R38", "R44", "R45"))


def _market_day(dt, account):
    if account != "us":
        return dt.date()
    # 项目全部时间戳为北京时间；美东与北京在夏令时相差 12 小时，否则 13 小时。
    def sunday(month, ordinal):
        day = date(dt.year, month, 1)
        return day + timedelta(days=(6 - day.weekday()) % 7 + 7 * (ordinal - 1))
    dst = datetime.combine(sunday(3, 2), datetime.min.time()).replace(hour=15, tzinfo=BJT)
    std = datetime.combine(sunday(11, 1), datetime.min.time()).replace(hour=14, tzinfo=BJT)
    return (dt - timedelta(hours=12 if dst <= dt < std else 13)).date()


def observe(account, candidate, tech, blocks, gate_fn, tech_fn, *, path=LOG, now=None):
    """只记录首次遇到的 BUY 候选，覆盖闸门放行和拦截；证据不足单记 unknown。"""
    now = now or datetime.now(BJT)
    now = now.replace(tzinfo=BJT) if now.tzinfo is None else now.astimezone(BJT)
    market_day = _market_day(now, account).isoformat()
    cid = candidate.get("candidateId")
    if account not in ACCOUNTS or not cid or now.date().isoformat() < START or market_day < START:
        return
    source = "\n".join(inspect.getsource(fn) for fn in (gate_fn, tech_fn))
    version = hashlib.sha256(source.encode("utf-8")).hexdigest()[:16]
    rows = _audit_chain.read_rows(path)
    if any(isinstance(r, dict) and r.get("account") == account and r.get("candidateId") == cid for r in rows):
        return
    subrules = sorted({rule for rule, _ in (blocks or [])} & RULES)
    # 规则触发可确认则记拦截；缺少指标时不能把「未判定」当成放行。
    complete = bool(tech and not tech.get("stale") and all(
        tech.get(k) is not None for k in ("pct", "ret20", "volRatio")))
    group = "blocked" if subrules else "passed" if blocks is not None and complete else "unknown"
    _audit_chain.append_line(path, "forward-buy", {
        "study": STUDY, "version": version, "observedAt": now.isoformat(timespec="seconds"),
        "marketDate": market_day, "account": account, "candidateId": cid,
        "code": candidate.get("code"), "group": group, "rules": subrules,
        "executionBlocks": sorted({rule for rule, _ in (blocks or [])} - RULES),
    })


def _positive(x):
    try:
        x = float(x)
        return x if x > 0 and math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _bars(cache, code, as_of):
    raw = cache.get(code.lower()) or {}
    bars = raw.get("bars", []) if isinstance(raw, dict) else raw
    # 截止日必须已完整收盘；不使用当日尚未收齐的日K。
    return {str(b[0]): (_positive(b[1]), _positive(b[2])) for b in bars
            if isinstance(b, (list, tuple)) and len(b) >= 3 and str(b[0]) < as_of}


def _net_ret(entry, exit_, account):
    buy = NOTIONAL * (1 + SLIPPAGE)
    sell = NOTIONAL * exit_ / entry * (1 - SLIPPAGE)
    if account == "us":
        buy_fee, sell_fee = 0, round(sell * 0.000023, 2)
    else:
        buy_fee = round(max(buy * 0.00025, 5) + buy * 0.00001, 2)
        sell_fee = round(max(sell * 0.00025, 5) + sell * 0.00051, 2)
    return ((sell - sell_fee) / (buy + buy_fee) - 1) * 100


def evaluate(rows, cache, as_of):
    """按账户、闸门代码版本分组；同股同日只取首次观察。"""
    cutoff = date.fromisoformat(as_of).isoformat()
    cache = {str(k).lower(): v for k, v in cache.items()}
    grouped, counts, seen = defaultdict(lambda: defaultdict(list)), defaultdict(Counter), set()
    for r in sorted((r for r in rows if isinstance(r, dict)), key=lambda r: r.get("observedAt") or ""):
        account, code, session = r.get("account"), r.get("code"), r.get("marketDate", "")
        group, version = r.get("group"), r.get("version")
        if (r.get("study") != STUDY or account not in ACCOUNTS or not code or not version
                or group not in ("blocked", "passed", "unknown") or not START <= session < cutoff):
            continue
        try:
            seen_at = datetime.fromisoformat(r["observedAt"])
            if seen_at.tzinfo is None or _market_day(seen_at.astimezone(BJT), account).isoformat() != session:
                continue
        except (KeyError, TypeError, ValueError):
            continue
        key = (account, version)
        sample = (*key, code.lower(), session)
        if sample in seen:
            counts[key]["duplicate"] += 1
            continue
        seen.add(sample)
        counts[key][group + "Observed"] += 1
        if group == "unknown":
            continue
        benchmark = _bars(cache, ACCOUNTS[account], cutoff)
        stock = _bars(cache, code, cutoff)
        if not benchmark or not stock:
            counts[key]["missingData"] += 1
            continue
        sessions = sorted(d for d in benchmark if d > session)
        if len(sessions) < HORIZON:
            counts[key]["notMature"] += 1
            continue
        start, end = sessions[0], sessions[HORIZON - 1]
        entry, exit_ = stock.get(start, (None, None))[0], stock.get(end, (None, None))[1]
        idx_open, idx_close = benchmark[start][0], benchmark[end][1]
        if not all((entry, exit_, idx_open, idx_close)):
            counts[key]["missingData"] += 1
            continue
        net = _net_ret(entry, exit_, account)
        excess = net - (idx_close / idx_open - 1) * 100
        grouped[key][group].append((net, excess))
    results = []
    for (account, version), count in sorted(counts.items()):
        pairs = grouped[(account, version)]
        ready = all(len(pairs[g]) >= MIN_PER_GROUP for g in ("blocked", "passed"))
        groups = {}
        for g in ("blocked", "passed"):
            values = pairs[g]
            groups[g] = {"n": len(values), "meanNetPct": round(mean(x[0] for x in values), 4) if ready else None,
                         "meanExcessPct": round(mean(x[1] for x in values), 4) if ready else None,
                         "positiveNetCount": sum(x[0] > 0 for x in values),
                         "negativeNetCount": sum(x[0] < 0 for x in values)}
        results.append({"account": account, "version": version, "status": "descriptive" if ready else "insufficient",
                        "counts": dict(count), "groups": groups})
    return {"study": STUDY, "start": START, "asOfExclusive": cutoff, "horizon": HORIZON,
            "minPerGroup": MIN_PER_GROUP, "slippageBpsPerSide": SLIPPAGE * 10000, "notional": NOTIONAL,
            "status": "observing" if results else "no_samples", "results": results}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--log", type=Path, default=LOG)
    ap.add_argument("--kline", type=Path, default=ROOT / "snap" / "kline_cache.json")
    ap.add_argument("--benchmark", type=Path, help="可选独立基准日K JSON，按指数代码为键")
    # 默认取较早的美东日期作为排他上界，兼顾两个市场，宁少一天也不误用未收盘数据。
    ap.add_argument("--as-of", default=_market_day(datetime.now(BJT), "us").isoformat())
    args = ap.parse_args()
    rows = _audit_chain.read_rows(args.log)
    if not _audit_chain.verify_rows(rows)[0] or any(not r.get("_chain") for r in rows if isinstance(r, dict)):
        ap.error("观察日志校验失败，拒绝生成结论")
    cache = json.loads(args.kline.read_text(encoding="utf-8")) if args.kline.exists() else {}
    cache = {str(k).lower(): v for k, v in cache.items()}
    if args.benchmark:
        data = json.loads(args.benchmark.read_text(encoding="utf-8"))
        indexes = {c.lower() for c in ACCOUNTS.values()}
        cache.update({str(k).lower(): v for k, v in data.items() if str(k).lower() in indexes})
    print(json.dumps(evaluate(rows, cache, args.as_of), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
