# -*- coding: utf-8 -*-
"""最近一个月（2026-11-20~12-19）反事实回放：硬闸门 + 账户表现 + 被否后验 + 评分分层。

只读本地快照（snap/2026-12-19 三户 state）与日K缓存（snap/kline_cache.json，截至 12-18）。
与 week_replay.py 的差别：
  · 窗口 30 天、45 条 BUY（上周只有 5 条）
  · 12-08 前的 reviewLog 没有结构化 metrics → 用「日K as-of + priceAtReview」重建 pct/ret20，
    量比优先从 note 文本正则取，R1 分量从 note 的「R1命中:...」取
  · 只回放规则类闸门（R35/R41/R24/R19/R38/R39）；预算/当日限买/熔断需要历史 cap、council，
    本地快照里没有，不计入（真实闸门只会更严，不会更松）
  · 基准 = 账户 state.history.mret（服务端记录的指数累计点位），用于超额/剥离市场 beta
前视控制：只取 review 时点之前（session 日之前）的日K bar 算 pct/ret20；前向收益取
  session 日之后的 bar（12-18 之后无数据的标 NA，不补不猜）。
"""
import datetime
import json
import os
import re
import sys
from collections import Counter

ROOT = r"C:/Users/49928/WorkBuddy/2026-09-30-19-04-40"
sys.path.insert(0, ROOT)
sys.stdout.reconfigure(encoding="utf-8")
import _intraday as I

ACC = ("us", "cn_conservative", "cn_aggressive")
START, END = "2026-11-20", "2026-12-19"
K = json.load(open(os.path.join(ROOT, "snap", "kline_cache.json"), encoding="utf-8"))
KM = {c.lower(): c for c in K}

_IDX = {}
for _acc, _mkt in (("us", "us"), ("cn_conservative", "cn")):
    _st = json.load(open(os.path.join(ROOT, "snap", "2026-12-19", "state_%s.json" % _acc), encoding="utf-8"))
    _IDX[_mkt] = {str(h["date"]): float(h.get("mret") or 0) for h in (_st.get("history") or [])}
_IDX["us"].update({str(h["date"]): float(h.get("mret") or 0)
                   for h in (json.load(open(os.path.join(ROOT, "snap", "2026-12-19", "state_us.json"),
                                            encoding="utf-8")).get("history") or [])})


def bars(code):
    c = KM.get(str(code).lower())
    return (K.get(c) or {}).get("bars") or [] if c else []


def session_date(ts, code):
    dt = datetime.datetime.strptime(str(ts)[:19], "%Y-%m-%d %H:%M:%S")
    if str(code).lower().startswith("us"):
        dt -= datetime.timedelta(hours=13)      # 北京 = 美东冬令时 +13h
    return dt.strftime("%Y-%m-%d")


def idx_ret(mkt, d0, d1):
    """指数区间收益（%）：history.mret 是指数累计点位（idx-100），取 d0/d1 最近可用日期。"""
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


def derive_tech(r, b):
    """返回 (tech, delta, 来源)。结构化 metrics 优先，否则日K as-of + note 文本。"""
    code = r.get("code"); px = float(r.get("priceAtReview") or 0)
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
    """个股前向收益 − 同区间指数收益（百分点）；无数据返回 None。"""
    r = fwd_ret(b, sd, px, k) if k is not None else to_end(b, sd, px, end_bar)
    d1 = stock_target_date(b, sd, k, end_bar)
    if r is None or d1 is None:
        return None
    br = idx_ret(mkt, sd, d1)
    return None if br is None else r - br


# ---------- 1. 月度账户表现 ----------
print("=" * 78)
print("① 账户月度表现（2026-11-20 收盘 → 2026-12-19 收盘，快照口径）")
tot0s, tot1s = {}, {}
for acc in ACC:
    s0 = json.load(open(os.path.join(ROOT, "snap", "2026-11-20", "state_%s.json" % acc), encoding="utf-8"))
    s1 = json.load(open(os.path.join(ROOT, "snap", "2026-12-19", "state_%s.json" % acc), encoding="utf-8"))
    mv = lambda s: sum(float(h.get("price") or 0) * int(h.get("shares") or 0)
                       for h in (s.get("holdings") or []) if (h.get("shares") or 0) > 0)
    t0 = float(s0.get("cash") or 0) + mv(s0)
    t1 = float(s1.get("cash") or 0) + mv(s1)
    tot0s[acc], tot1s[acc] = t0, t1
    hist = [h for h in (s1.get("history") or []) if START <= str(h.get("date")) <= END]
    curve = [t0] + [float(h.get("total") or 0) for h in hist]
    peak = curve[0]; mdd = 0.0
    for v in curve[1:]:
        peak = max(peak, v)
        if peak:
            mdd = min(mdd, (v / peak - 1) * 100)
    tr = [t for t in (s1.get("trades") or []) if START <= str(t.get("time"))[:10] <= END]
    buys = [t for t in tr if t.get("side") == "买入"]; sells = [t for t in tr if t.get("side") != "买入"]
    _mk = "us" if acc == "us" else "cn"
    _ir = idx_ret(_mk, str(s0["history"][-1]["date"]), str(s1["history"][-1]["date"]))
    print("  [%s] %.0f → %.0f  %+.2f%%（指数 %s） 最大回撤 %.2f%%  成交 %d 笔（买%d/卖%d）  realized %.0f → %.0f（%+.0f）"
          % (acc, t0, t1, (t1 / t0 - 1) * 100,
             ("%+.2f%%" % _ir) if _ir is not None else "NA", mdd, len(tr), len(buys), len(sells),
             float(s0.get("realized") or 0), float(s1.get("realized") or 0),
             float(s1.get("realized") or 0) - float(s0.get("realized") or 0)))
    if acc.startswith("cn"):
        odd = [t for t in buys if int(t.get("qty") or 0) % 100 != 0]
        print("       A股买入非整手：%d/%d 笔" % (len(odd), len(buys)))
t0all, t1all = sum(tot0s.values()), sum(tot1s.values())
print("  三户合计 %.0f → %.0f  %+.2f%%" % (t0all, t1all, (t1all / t0all - 1) * 100))

# ---------- 2. 硬闸门回放 ----------
print("=" * 78)
print("② 硬闸门回放（窗口内全部 BUY 裁决，规则类闸门 R35/R41/R24/R19/R38；不含预算/限买/熔断）")
blocked_all, allowed_all, missing = [], [], []
src_cnt = {}
for acc in ACC:
    s = json.load(open(os.path.join(ROOT, "snap", "2026-12-19", "state_%s.json" % acc), encoding="utf-8"))
    rw = [r for r in (s.get("reviewLog") or []) if START <= str(r.get("reviewedAt", ""))[:10] <= END]
    buys = [r for r in rw if str(r.get("verdict")).upper() == "BUY"]
    print("  [%s] BUY %d 条" % (acc, len(buys)))
    for r in buys:
        ts = str(r.get("reviewedAt")); code = r.get("code"); px = float(r.get("priceAtReview") or 0)
        b = bars(code); sd = session_date(ts, code)
        tech, delta, src = derive_tech(r, b)
        src_cnt[src] = src_cnt.get(src, 0) + 1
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
        rec = {"acc": acc, "ts": ts, "code": code, "name": r.get("name"), "px": px,
               "sd": sd, "mkt": mkt,
               "fillPrice": r.get("fillPrice"), "fillTime": r.get("fillTime"),
               "delta": delta, "held": bool(held), "f5": f5, "f3": f3, "te": te,
               "trig": [x[0] for x in out], "msg": ["%s %s" % (a, bb) for a, bb in out],
               "ret20": tech.get("ret20") if tech else None,
               "pct": tech.get("pct") if tech else None, "vr": tech.get("volRatio") if tech else None}
        if miss:
            missing.append({"acc": acc, "ts": ts, "code": code, "delta": delta})
        elif out:
            blocked_all.append(rec)
        else:
            allowed_all.append(rec)
        fmt = lambda v: ("%+.1f%%" % v) if v is not None else "  NA "
        print("    %s %-10s px=%7.2f δ=%-4s%s 后3=%s 后5=%s 至今=%s  → %s"
              % (ts[:16], code, px, ("%.1f" % delta) if delta is not None else "NA",
                 " 持仓" if held else "     ", fmt(f3), fmt(f5), fmt(te),
                 "数据缺失(未判定)" if miss else ("放行" if not out else "拦截: " + "；".join(rec["msg"]))))
print("  数据来源: %s ｜ 数据缺失未判定: %d 条 %s" % (
    src_cnt, len(missing), ",".join("%s %s" % (m["acc"], m["code"]) for m in missing)))


def summ(lst, label):
    n = len(lst)
    if not n:
        print("  %s：0 条" % label); return
    def avg(key):
        vs = [x[key] for x in lst if x[key] is not None]
        return (sum(vs) / len(vs), len(vs)) if vs else (None, 0)
    a5, n5 = avg("f5"); ae, ne = avg("te"); a3, n3 = avg("f3")
    ex = [z for x in lst for z in [excess_ret(bars(x["code"]), x["sd"], x["px"], x["mkt"], None)]
          if z is not None]
    win = sum(1 for x in lst if x["te"] is not None and x["te"] > 0)
    neg = sum(1 for x in lst if x["te"] is not None and x["te"] < 0)
    print("  %s：%d 条 | 后3均 %s(%d) | 后5均 %s(%d) | 至今均 %s(%d) | 至今超额 %s(%d) | 至今盈/亏 %d/%d"
          % (label, n,
             ("%+.2f%%" % a3) if a3 is not None else "NA", n3,
             ("%+.2f%%" % a5) if a5 is not None else "NA", n5,
             ("%+.2f%%" % ae) if ae is not None else "NA", ne,
             ("%+.2f%%" % (sum(ex) / len(ex))) if ex else "NA", len(ex), win, neg))


summ(blocked_all, "被闸门拦截")
summ(allowed_all, "闸门放行")
summ(blocked_all + allowed_all, "全部 BUY")
print("  拦截原因分布:", dict(Counter(t for x in blocked_all for t in x["trig"])))

# 被拦单实际已成交的，按该账户后续真实成交做 FIFO 生命周期归因：
#   这笔买入的股份若之后被卖出 → 记已实现盈亏；到 12-18 仍持有 → 按 12-18 收盘记浮动盈亏（未扣费）。
from collections import deque


def lot_lifecycle(state, code, match_keys):
    """match_keys = {(time[:19], price, qty)} 标记被拦的买入；返回 (已实现, 浮动, 明细行)。"""
    tr = sorted([t for t in (state.get("trades") or [])
                 if (t.get("code") or "").lower() == code.lower()],
                key=lambda t: str(t.get("time") or ""))
    lots = deque()   # [剩余股数, 买价, 是否被拦, 买入时间]
    real, mark, lines = 0.0, 0.0, []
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
                lot = lots[0]
                take = min(left, lot[0])
                if lot[2]:
                    real += take * (p - lot[1])
                    lines.append("%s 卖 %d@%.2f 对 %.2f → %+.0f" % (lot[3][5:], take, p, lot[1], take * (p - lot[1])))
                lot[0] -= take; left -= take
                if lot[0] == 0:
                    lots.popleft()
    for lot in lots:
        if lot[2] and endc:
            mark += lot[0] * (endc - lot[1])
            lines.append("%s 买 %d@%.2f 仍持→12-18收%.2f → %+.0f" % (lot[3][5:], lot[0], lot[1], endc, lot[0] * (endc - lot[1])))
    return real, mark, lines


saved = []
for x in blocked_all:
    st = json.load(open(os.path.join(ROOT, "snap", "2026-12-19", "state_%s.json" % x["acc"]), encoding="utf-8"))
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
        saved.append((x["acc"], x["code"], qty, real, mark, real + mark, lines))
print("  被拦 BUY 中实际已成交 %d 条：按真实成交 FIFO 归因合计 %+.0f 元（已实现 %+.0f + 浮盈亏 %+.0f；负=若放行会亏）"
      % (len(saved), sum(x[5] for x in saved), sum(x[3] for x in saved), sum(x[4] for x in saved)))
for x in saved:
    print("    %-16s %-10s %5d股  合计 %+6.0f 元（%s）" % (x[0], x[1], x[2], x[5], "；".join(x[6])))

# ---------- 3. 被否（HOLD）候选后验 ----------
print("=" * 78)
print("③ 被否候选（HOLD）后验：review 价 → 后 5 个交易日收盘（括号内为减指数超额）")
for acc in ACC:
    s = json.load(open(os.path.join(ROOT, "snap", "2026-12-19", "state_%s.json" % acc), encoding="utf-8"))
    rw = [r for r in (s.get("reviewLog") or []) if START <= str(r.get("reviewedAt", ""))[:10] <= END
          and str(r.get("verdict")).upper() == "HOLD"]
    rs = []; exs = []; no_data = 0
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
        else:
            no_data += 1
    if rs:
        rs_sorted = sorted(rs)
        med = rs_sorted[len(rs_sorted) // 2]
        up3 = sum(1 for x in rs if x > 3); dn3 = sum(1 for x in rs if x < -3)
        print("  [%s] HOLD 共 %d 条，有后5日数据 %d（无数据/未满期 %d）：均值 %+.2f%% 中位 %+.2f%% 超额 %+.2f%% ｜ >+3%% %d / <-3%% %d"
              % (acc, len(rw), len(rs), no_data, sum(rs) / len(rs), med,
                 (sum(exs) / len(exs)) if exs else 0.0, up3, dn3))

# ---------- 4. delta 分层（BUY+HOLD 全候选） ----------
print("=" * 78)
print("④ delta 分层 vs 后 5 日收益（窗口内所有有 delta 的裁决，超额=减同区间指数）")
buckets = [("δ<2.0", -99, 2.0), ("2.0≤δ<2.5", 2.0, 2.5), ("2.5≤δ<3.0", 2.5, 3.0), ("δ≥3.0", 3.0, 99)]
bmap = {k[0]: [] for k in buckets}
for acc in ACC:
    s = json.load(open(os.path.join(ROOT, "snap", "2026-12-19", "state_%s.json" % acc), encoding="utf-8"))
    for r in (s.get("reviewLog") or []):
        ts = str(r.get("reviewedAt", ""))
        if not (START <= ts[:10] <= END):
            continue
        code = r.get("code"); px = float(r.get("priceAtReview") or 0)
        if not px or not bars(code):
            continue
        tech, delta, src = derive_tech(r, bars(code))
        if delta is None:
            continue
        sd = session_date(ts, code)
        f5 = fwd_ret(bars(code), sd, px, 5)
        if f5 is None:
            continue
        mkt = "us" if (code or "").lower().startswith("us") else "cn"
        ex = excess_ret(bars(code), sd, px, mkt, 5)
        for name, lo, hi in buckets:
            if lo <= delta < hi:
                bmap[name].append((f5, ex)); break
for name, lo, hi in buckets:
    vs = bmap[name]
    if vs:
        xs = [x[1] for x in vs if x[1] is not None]
        print("  %-10s n=%-4d 后5均值 %+.2f%%  中位 %+.2f%%  胜率(>0) %.0f%%  ｜超额均值 %s(%d)"
              % (name, len(vs), sum(x[0] for x in vs) / len(vs), sorted(x[0] for x in vs)[len(vs) // 2],
                 100.0 * sum(1 for x in vs if x[0] > 0) / len(vs),
                 ("%+.2f%%" % (sum(xs) / len(xs))) if xs else "NA", len(xs)))

# ---------- 5. 落盘明细 ----------
out = {"window": [START, END], "blocked": blocked_all, "allowed": allowed_all, "missing": missing}
json.dump(out, open(os.path.join(ROOT, "_audit_tmp", "month_replay_result.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print("\n明细 → _audit_tmp/month_replay_result.json")
