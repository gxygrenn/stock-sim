# -*- coding: utf-8 -*-
"""全周期（2026-10-08~12-19，账户上线以来全部数据）反事实回放。

背景：模拟账户 2026-10-08/09 才开立，没有半年数据；可用最长窗口约 2.4 个月（50 个交易日）。
数据：日K缓存 180 根（2026-03~12-18）；reviewLog 由 snap/2026-* 全部快照按
      (reviewedAt, code, verdict) 去重拼接（各快照最多留 200/600 条，拼接后覆盖 10-12 起全部裁决）。
口径与 month_replay.py 完全一致，只把窗口拉长并分两段：
  A 段（≤11-27）：R24 尚未收紧/R1 门槛 2.5 前后，规则雏形期
  B 段（≥11-28）：R24 收紧、R29-R31、zombieSeat、12-08 结构化契约等均已上线
只读，不改线上。
"""
import datetime
import glob
import json
import os
import re
import sys
from collections import Counter, deque

ROOT = r"C:/Users/49928/WorkBuddy/2026-09-30-19-04-40"
sys.path.insert(0, ROOT)
sys.stdout.reconfigure(encoding="utf-8")
import _intraday as I

ACC = ("us", "cn_conservative", "cn_aggressive")
START, END = "2026-10-08", "2026-12-19"
SPLIT = "2026-11-28"
K = json.load(open(os.path.join(ROOT, "snap", "kline_cache.json"), encoding="utf-8"))
KM = {c.lower(): c for c in K}
STATES = {a: json.load(open(os.path.join(ROOT, "snap", "2026-12-19", "state_%s.json" % a), encoding="utf-8"))
          for a in ACC}

_IDX = {}
for _acc, _mkt in (("us", "us"), ("cn_conservative", "cn")):
    _IDX[_mkt] = {str(h["date"]): float(h.get("mret") or 0)
                  for h in (STATES[_acc].get("history") or [])}


def bars(code):
    c = KM.get(str(code).lower())
    return (K.get(c) or {}).get("bars") or [] if c else []


def session_date(ts, code):
    dt = datetime.datetime.strptime(str(ts)[:19], "%Y-%m-%d %H:%M:%S")
    if str(code).lower().startswith("us"):
        dt -= datetime.timedelta(hours=13)
    return dt.strftime("%Y-%m-%d")


def idx_ret(mkt, d0, d1):
    m = _IDX.get(mkt) or {}
    a = [d for d in m if d <= d0]
    b = [d for d in m if d <= d1]
    if not a or not b:
        return None
    l0, l1 = 100 + m[max(a)], 100 + m[max(b)]
    return (l1 / l0 - 1) * 100 if l0 else None


def replay_positions(trades, upto):
    pos = {}
    for t in sorted(trades or [], key=lambda x: str(x.get("time") or "")):
        if str(t.get("time") or "") >= upto:
            break
        c = (t.get("code") or "").lower()
        q = int(t.get("qty") or 0)
        p = float(t.get("price") or 0)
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


def merged_review(acc):
    seen = {}
    for d in sorted(os.path.basename(x) for x in glob.glob(os.path.join(ROOT, "snap", "2026-*"))):
        p = os.path.join(ROOT, "snap", d, "state_%s.json" % acc)
        if not os.path.exists(p):
            continue
        s = json.load(open(p, encoding="utf-8"))
        for r in s.get("reviewLog") or []:
            key = (str(r.get("reviewedAt")), str(r.get("code")), str(r.get("verdict")))
            seen[key] = r      # 后来的快照覆盖，拿到最终 outcome/fill
    return sorted(seen.values(), key=lambda r: str(r.get("reviewedAt")))


def derive_tech(r, b):
    code = r.get("code")
    px = float(r.get("priceAtReview") or 0)
    m = r.get("metrics") or {}
    sd = session_date(r.get("reviewedAt"), code)
    if m.get("delta") is not None:
        tech = {"pct": m.get("pct"), "ret20": m.get("ret20"), "volRatio": m.get("volRatio"),
                "comps": m.get("r1") or [], "last": px, "stale": m.get("volRatio") is None}
        return tech, float(m["delta"]), "metrics"
    note = r.get("note") or ""
    dm = re.search(r"(?:delta|δ|Δ)\s*=?\s*([+-]?[0-9]+(?:\.[0-9]+)?)", note)
    delta = float(dm.group(1)) if dm else None
    if not b or not px:
        return None, delta, "missing"
    prior = [x for x in b if x[0] < sd]
    if len(prior) < 21:
        return None, delta, "missing"
    pct = (px / prior[-1][2] - 1) * 100
    closes = [x[2] for x in prior] + [px]
    r20 = (closes[-1] / closes[-21] - 1) * 100
    vr = None
    mm = re.search(r"量比\s*([0-9]+(?:\.[0-9]+)?)", note)
    if mm:
        vr = float(mm.group(1))
    hit = re.search(r"R1命中[:：]([^】]*)", note)
    comps = []
    if hit:
        comps = [x.strip() for x in re.split(r"[+＋、,，]", hit.group(1)) if x.strip()
                 and x.strip() in ("多头排列", "相对强度高", "20日新高", "放量上涨", "阳线突破")]
    else:
        ma = lambda k: sum(closes[-k:]) / k
        highs = [x[3] for x in prior] + [px]
        n = len(closes)
        bull = ma(5) > ma(20) > (ma(60) if n >= 60 else ma(20))
        nh = px >= max(highs[-20:])
        rs = bool(r20 > 15 and n > 61 and (px / closes[-61] - 1) * 100 > 5)
        if bull: comps.append("多头排列")
        if rs: comps.append("相对强度高")
        if nh: comps.append("20日新高")
        if vr is not None and vr > 2.0 and pct >= 0: comps.append("放量上涨")
        if nh and pct >= 0: comps.append("阳线突破")
    tech = {"pct": round(pct, 2), "ret20": round(r20, 2), "volRatio": vr,
            "comps": comps, "last": px, "stale": False}
    return tech, delta, "derived"


def fwd_ret(b, sd, px, k):
    f = [x for x in b if x[0] > sd]
    if len(f) < k or not px:
        return None
    return (f[k - 1][2] / px - 1) * 100


def to_end(b, sd, px, end_bar="2026-12-18"):
    f = [x for x in b if sd < x[0] <= end_bar]
    if not f or not px:
        return None
    return (f[-1][2] / px - 1) * 100


def stock_target_date(b, sd, k, end_bar="2026-12-18"):
    f = [x for x in b if sd < x[0] <= end_bar]
    if k is None:
        return f[-1][0] if f else None
    return f[k - 1][0] if len(f) >= k else None


def excess_ret(b, sd, px, mkt, k, end_bar="2026-12-18"):
    r = fwd_ret(b, sd, px, k) if k is not None else to_end(b, sd, px, end_bar)
    d1 = stock_target_date(b, sd, k, end_bar)
    if r is None or d1 is None:
        return None
    br = idx_ret(mkt, sd, d1)
    return None if br is None else r - br


# ---------- 1. 账户全周期与分段 ----------
print("=" * 84)
print("① 账户实际表现（数据=账户上线以来全部 history；指数=state.history.mret）")
for acc in ACC:
    h = STATES[acc]["history"]
    print("  [%s] %s → %s（%d 个交易日）" % (acc, h[0]["date"], h[-1]["date"], len(h)))
    for lab, d0, d1 in (("全期", "2026-10-08", "2026-12-19"),
                        ("A 段 ≤11-27", "2026-10-08", "2026-11-27"),
                        ("B 段 11-28~12-19", "2026-11-28", "2026-12-19"),
                        ("其中 12 月", "2026-12-01", "2026-12-19")):
        xs = [x for x in h if d0 <= str(x["date"]) <= d1]
        if len(xs) < 2:
            continue
        a, b = xs[0], xs[-1]
        r = (b["total"] / a["total"] - 1) * 100
        ir = ((100 + b.get("mret", 0)) / (100 + a.get("mret", 0)) - 1) * 100
        peak = a["total"]; mdd = 0.0
        for x in xs:
            peak = max(peak, x["total"]); mdd = min(mdd, (x["total"] / peak - 1) * 100)
        print("    %-18s 账户 %+6.2f%% 指数 %+6.2f%% 超额 %+6.2fpp 回撤 %6.2f%%（%s~%s）"
              % (lab, r, ir, r - ir, mdd, a["date"], b["date"]))
t0 = sum(100000.0 for _ in ACC)
t1 = sum(float(STATES[a].get("cash") or 0) + sum(float(h.get("price") or 0) * int(h.get("shares") or 0)
                                                  for h in STATES[a].get("holdings") or []) for a in ACC)
print("  三户合计 100000×3 → %.0f  %+.2f%%" % (t1, (t1 / t0 - 1) * 100))

# ---------- 2. 硬闸门全周期回放 ----------
print("=" * 84)
print("② 硬闸门回放（全周期全部 BUY 裁决；规则闸门 R35/R41/R24/R19/R38；不含预算/限买/熔断）")
blocked, allowed, missing = [], [], []
src_cnt = Counter()
buy_total = 0
for acc in ACC:
    s = STATES[acc]
    rw = [r for r in merged_review(acc) if START <= str(r.get("reviewedAt", ""))[:10] <= END]
    buys = [r for r in rw if str(r.get("verdict")).upper() == "BUY"]
    buy_total += len(buys)
    for r in buys:
        ts = str(r.get("reviewedAt")); code = r.get("code")
        px = float(r.get("priceAtReview") or 0)
        b = bars(code); sd = session_date(ts, code)
        tech, delta, src = derive_tech(r, b)
        src_cnt[src] += 1
        pos = replay_positions(s.get("trades"), ts)
        hold_map = {c: {"cost": v[1], "price": px, "shares": v[0], "peak": v[1]} for c, v in pos.items()}
        held = pos.get((code or "").lower())
        miss = (tech is None or delta is None)
        out = [] if miss else I._buy_gate(
            {"code": code, "verdict": "BUY", "metrics": {"delta": delta}},
            s, {"code": code, "delta": delta, "reason": ""}, tech,
            {"ok": True}, None, hold_map, 100000)
        f5 = fwd_ret(b, sd, px, 5); f3 = fwd_ret(b, sd, px, 3); te = to_end(b, sd, px)
        mkt = "us" if (code or "").lower().startswith("us") else "cn"
        rec = {"acc": acc, "ts": ts, "code": code, "name": r.get("name"), "px": px, "sd": sd, "mkt": mkt,
               "fillTime": r.get("fillTime"), "outcome": r.get("outcome"),
               "delta": delta, "held": bool(held), "f3": f3, "f5": f5, "te": te,
               "trig": [x[0] for x in out], "msg": ["%s %s" % (a, bb) for a, bb in out],
               "ret20": tech.get("ret20") if tech else None,
               "pct": tech.get("pct") if tech else None, "vr": tech.get("volRatio") if tech else None,
               "period": "A" if ts[:10] < SPLIT else "B"}
        if miss:
            missing.append(rec)
        elif out:
            blocked.append(rec)
        else:
            allowed.append(rec)
print("  BUY 总数 %d（A 段 ≤11-27：%d，B 段 ≥11-28：%d）；数据来源 %s；数据缺失未判定 %d"
      % (buy_total, sum(1 for r in blocked + allowed if r["period"] == "A"),
         sum(1 for r in blocked + allowed if r["period"] == "B"), dict(src_cnt), len(missing)))


def summ(lst, label):
    n = len(lst)
    if not n:
        print("  %s：0 条" % label); return
    def avg(key):
        vs = [x[key] for x in lst if x[key] is not None]
        return (sum(vs) / len(vs), len(vs)) if vs else (None, 0)
    a5, n5 = avg("f5"); ae, ne = avg("te"); a3, n3 = avg("f3")
    ex = [z for x in lst for z in [excess_ret(bars(x["code"]), x["sd"], x["px"], x["mkt"], None)] if z is not None]
    win = sum(1 for x in lst if x["te"] is not None and x["te"] > 0)
    neg = sum(1 for x in lst if x["te"] is not None and x["te"] < 0)
    print("  %s：%d 条 | 后3均 %s(%d) | 后5均 %s(%d) | 至12-18均 %s(%d) | 超额 %s(%d) | 盈/亏 %d/%d"
          % (label, n, ("%+.2f%%" % a3) if a3 is not None else "NA", n3,
             ("%+.2f%%" % a5) if a5 is not None else "NA", n5,
             ("%+.2f%%" % ae) if ae is not None else "NA", ne,
             ("%+.2f%%" % (sum(ex) / len(ex))) if ex else "NA", len(ex), win, neg))


for P, lab in (("A", "A 段 ≤11-27"), ("B", "B 段 ≥11-28")):
    print(" --", lab)
    summ([x for x in blocked if x["period"] == P], "被闸门拦截")
    summ([x for x in allowed if x["period"] == P], "闸门放行")
    summ([x for x in blocked + allowed if x["period"] == P], "全部 BUY")
    print("    拦截原因:", dict(Counter(t for x in blocked if x["period"] == P for t in x["trig"])))
summ(blocked, "全期被拦截"); summ(allowed, "全期放行"); summ(blocked + allowed, "全期全部 BUY")
print("  全期拦截原因:", dict(Counter(t for x in blocked for t in x["trig"])))


def lot_lifecycle(state, code, match_keys):
    tr = sorted([t for t in (state.get("trades") or [])
                 if (t.get("code") or "").lower() == code.lower()], key=lambda t: str(t.get("time") or ""))
    lots = deque(); real = 0.0; mark = 0.0; lines = []
    endc = bars(code)[-1][2] if bars(code) else None
    for t in tr:
        q = int(t.get("qty") or 0); p = float(t.get("price") or 0)
        if q <= 0 or p <= 0:
            continue
        if t.get("side") == "买入":
            key = (str(t["time"])[:19], p, q)
            lots.append([q, p, key in match_keys, str(t["time"])[:16]])
        else:
            left = q
            while left > 0 and lots:
                lot = lots[0]; take = min(left, lot[0])
                if lot[2]:
                    real += take * (p - lot[1])
                    lines.append("%s 卖%d@%.2f→%+.0f" % (lot[3][5:], take, p, take * (p - lot[1])))
                lot[0] -= take; left -= take
                if lot[0] == 0:
                    lots.popleft()
    for lot in lots:
        if lot[2] and endc:
            mark += lot[0] * (endc - lot[1])
            lines.append("%s 买%d@%.2f 持→12-18收%.2f→%+.0f"
                         % (lot[3][5:], lot[0], lot[1], endc, lot[0] * (endc - lot[1])))
    return real, mark, lines


saved = []
for x in blocked:
    st = STATES[x["acc"]]
    ft = str(x.get("fillTime") or "")
    keys = set()
    if ft:
        fdt = datetime.datetime.strptime(ft[:19], "%Y-%m-%d %H:%M:%S")
        for t in (st.get("trades") or []):
            if (t.get("code") or "").lower() != x["code"].lower() or t.get("side") != "买入":
                continue
            tdt = datetime.datetime.strptime(str(t["time"])[:19], "%Y-%m-%d %H:%M:%S")
            if abs((tdt - fdt).total_seconds()) <= 600:
                keys.add((str(t["time"])[:19], float(t.get("price") or 0), int(t.get("qty") or 0)))
    if keys:
        real, mark, lines = lot_lifecycle(st, x["code"], keys)
        qty = sum(k[2] for k in keys)
        saved.append({"acc": x["acc"], "code": x["code"], "name": x.get("name"), "ts": x["ts"],
                      "period": x["period"], "qty": qty, "real": real, "mark": mark,
                      "pnl": real + mark, "trig": x["trig"], "lines": lines})
print("=" * 84)
print("③ 被拦 BUY 的真实成交去向（FIFO：已卖记已实现，仍持按 12-18 收盘记浮盈亏；负=若放行会亏）")
print("  被拦 %d 条，其中当时已成交 %d 条，未成交/已废 %d 条"
      % (len(blocked), len(saved), len(blocked) - len(saved)))
for P, lab in (("A", "A 段 ≤11-27"), ("B", "B 段 ≥11-28"), (None, "全期")):
    xs = [s for s in saved if P is None or s["period"] == P]
    if xs:
        print("  %s：%d 条合计 %+.0f 元（已实现 %+.0f + 浮盈亏 %+.0f）→ 闸门避免盈亏 %+.0f 元"
              % (lab, len(xs), sum(s["pnl"] for s in xs), sum(s["real"] for s in xs),
                 sum(s["mark"] for s in xs), -sum(s["pnl"] for s in xs)))
print("  明细（按若放行会亏的钱从多到少）：")
for s in sorted(saved, key=lambda z: z["pnl"]):
    print("    %-16s %-10s %5d股 %+7.0f 元  %s  [%s]  %s"
          % (s["acc"], s["code"], s["qty"], s["pnl"], s["ts"][:16], ",".join(s["trig"]), "；".join(s["lines"])))
print("  未成交的被拦单：%d 条" % (len(blocked) - len(saved)))

# ---------- 3. HOLD 后验 ----------
print("=" * 84)
print("④ 被否 HOLD 后验（全期，review 价 → 后 5 日收盘）")
for acc in ACC:
    rw = [r for r in merged_review(acc) if START <= str(r.get("reviewedAt", ""))[:10] <= END
          and str(r.get("verdict")).upper() == "HOLD"]
    rs, exs = [], []
    mkt = "us" if acc == "us" else "cn"
    for r in rw:
        code = r.get("code"); px = float(r.get("priceAtReview") or 0)
        b = bars(code); sd = session_date(r.get("reviewedAt"), code)
        f5 = fwd_ret(b, sd, px, 5) if px else None
        if f5 is not None:
            rs.append(f5)
            z = excess_ret(b, sd, px, mkt, 5)
            if z is not None:
                exs.append(z)
    if rs:
        med = sorted(rs)[len(rs) // 2]
        print("  [%s] HOLD %d 条，有后5日数据 %d：均值 %+.2f%% 中位 %+.2f%% 超额 %+.2f%% ｜ >+3%% %d / <-3%% %d"
              % (acc, len(rw), len(rs), sum(rs) / len(rs), med,
                 (sum(exs) / len(exs)) if exs else 0, sum(1 for x in rs if x > 3), sum(1 for x in rs if x < -3)))

# ---------- 4. delta 分层 ----------
print("=" * 84)
print("⑤ delta 分层 vs 后 5 日收益（全期所有有 delta 的裁决）")
buckets = [("δ<2.0", -99, 2.0), ("2.0≤δ<2.5", 2.0, 2.5), ("2.5≤δ<3.0", 2.5, 3.0), ("δ≥3.0", 3.0, 99)]
bmap = {k[0]: [] for k in buckets}
for acc in ACC:
    for r in merged_review(acc):
        ts = str(r.get("reviewedAt", ""))
        if not (START <= ts[:10] <= END):
            continue
        code = r.get("code"); px = float(r.get("priceAtReview") or 0)
        if not px or not bars(code):
            continue
        tech, delta, _ = derive_tech(r, bars(code))
        if delta is None:
            continue
        sd = session_date(ts, code)
        f5 = fwd_ret(bars(code), sd, px, 5)
        if f5 is None:
            continue
        mkt = "us" if str(code).lower().startswith("us") else "cn"
        ex = excess_ret(bars(code), sd, px, mkt, 5)
        for name, lo, hi in buckets:
            if lo <= delta < hi:
                bmap[name].append((f5, ex, ts[:10] < SPLIT)); break
for name, lo, hi in buckets:
    vs = bmap[name]
    if vs:
        xs = [x[1] for x in vs if x[1] is not None]
        print("  %-10s n=%-4d 后5均值 %+.2f%% 中位 %+.2f%% 胜率 %.0f%% ｜超额 %s"
              % (name, len(vs), sum(x[0] for x in vs) / len(vs), sorted(x[0] for x in vs)[len(vs) // 2],
                 100.0 * sum(1 for x in vs if x[0] > 0) / len(vs),
                 ("%+.2f%%" % (sum(xs) / len(xs))) if xs else "NA"))

# ---------- 5. 落盘 ----------
out = {"window": [START, END], "split": SPLIT, "blocked": blocked, "allowed": allowed,
       "missing": missing, "saved": saved}
json.dump(out, open(os.path.join(ROOT, "_audit_tmp", "full_replay_result.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print("\n明细 → _audit_tmp/full_replay_result.json")
