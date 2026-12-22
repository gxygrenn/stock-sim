# -*- coding: utf-8 -*-
"""30 日因子回测探索：DSA quant_factors 类因子在本地 75 只池子上的增量价值与止损方案对比。

只读 snap/kline_cache.json（截至 2026-12-18，180 根日K），不改任何业务数据。
"""
import json, math, statistics as st, sys
from collections import defaultdict

sys.stdout.reconfigure(encoding="utf-8")
CACHE = json.load(open(r"C:\Users\49928\WorkBuddy\2026-09-30-19-04-40\snap\kline_cache.json", encoding="utf-8"))


def clean(bars):
    out = []
    for b in bars:
        d, o, c, h, l, v = b[0], float(b[1]), float(b[2]), float(b[3]), float(b[4]), float(b[5] or 0)
        if c <= 0 or o <= 0:
            continue
        h = max(h, o, c)
        l = min(l, o, c)
        if l <= 0:
            l = min(o, c)
        out.append((d, o, c, h, l, max(v, 0.0)))
    out.sort(key=lambda x: x[0])
    return out


def sma(xs, i, k):
    if i + 1 < k:
        return None
    return sum(xs[i - k + 1:i + 1]) / k


def wilder(vals, period):
    """vals: 0-index list of raw values（已对齐到 ATR/DI 序列）; 返回同长 list，前 period-1 为 None。"""
    out = [None] * len(vals)
    if len(vals) < period:
        return out
    s = sum(vals[:period])
    out[period - 1] = s / period
    for i in range(period, len(vals)):
        out[i] = (out[i - 1] * (period - 1) + vals[i]) / period
    return out


def atr_series(bars, period=14):
    tr = [0.0]
    for i in range(1, len(bars)):
        h, l, pc = bars[i][3], bars[i][4], bars[i - 1][2]
        tr.append(max(h - l, abs(h - pc), abs(l - pc)))
    return tr, wilder(tr, period)


def adx_series(bars, period=14):
    n = len(bars)
    pdi = [0.0] * n
    mdi = [0.0] * n
    dx = [0.0] * n
    trs = [0.0] * n
    pdm = [0.0] * n
    mdm = [0.0] * n
    for i in range(1, n):
        h, l, ph, pl, pc = bars[i][3], bars[i][4], bars[i - 1][3], bars[i - 1][4], bars[i - 1][2]
        trs[i] = max(h - l, abs(h - pc), abs(l - pc))
        up, dn = h - ph, pl - l
        pdm[i] = up if (up > dn and up > 0) else 0.0
        mdm[i] = dn if (dn > up and dn > 0) else 0.0
    str_ = wilder(trs[1:], period)
    sp = wilder(pdm[1:], period)
    sm = wilder(mdm[1:], period)
    adx = [None] * n
    adx_vals = []
    for i in range(1, n):
        a, p, m = str_[i - 1], sp[i - 1], sm[i - 1]
        if a and a > 0:
            pdi[i] = p / a * 100
            mdi[i] = m / a * 100
            dx[i] = abs(pdi[i] - mdi[i]) / (pdi[i] + mdi[i]) * 100 if (pdi[i] + mdi[i]) > 0 else 0.0
    # ADX: 首个 = 前 period 个 DX 均值（从第一个有效 DX 起）
    first = None
    for i in range(1, n):
        if dx[i] > 0 or pdi[i] > 0:
            first = i
            break
    if first is not None and first + period <= n:
        seed_i = first + period - 1
        adx[seed_i] = sum(dx[first:first + period]) / period
        for i in range(seed_i + 1, n):
            adx[i] = (adx[i - 1] * (period - 1) + dx[i]) / period
    return pdi, mdi, adx


def mfi_series(bars, period=14):
    n = len(bars)
    out = [None] * n
    tp = [(b[3] + b[4] + b[2]) / 3 for b in bars]
    for i in range(period, n):
        pos = neg = 0.0
        for j in range(i - period + 1, i + 1):
            mf = tp[j] * bars[j][5]
            if tp[j] > tp[j - 1]:
                pos += mf
            elif tp[j] < tp[j - 1]:
                neg += mf
        out[i] = 100.0 if neg <= 1e-12 else 100 - 100 / (1 + pos / neg)
    return out


def obv_trend(bars, i):
    """返回 'rising'/'falling'/'flat'（DSA 口径，用到 i 当日）。"""
    if i < 21:
        return None
    obv = [0.0] * (i + 1)
    for k in range(1, i + 1):
        if bars[k][2] > bars[k - 1][2]:
            obv[k] = obv[k - 1] + bars[k][5]
        elif bars[k][2] < bars[k - 1][2]:
            obv[k] = obv[k - 1] - bars[k][5]
        else:
            obv[k] = obv[k - 1]
    ma20 = sum(obv[i - 19:i + 1]) / 20
    scale = max(sum(b[5] for b in bars[i - 19:i + 1]) / 20, 1.0)
    delta = obv[i] - ma20
    chg = obv[i] - obv[i - 5]
    if delta > scale * 0.25 and chg >= 0:
        return "rising"
    if delta < -scale * 0.25 and chg <= 0:
        return "falling"
    return "flat"


def features(bars, i):
    cl = [b[2] for b in bars[:i + 1]]
    hi = [b[3] for b in bars[:i + 1]]
    vo = [b[5] for b in bars[:i + 1]]
    if len(cl) < 62:
        return None
    c, px = cl[i], cl[i]
    pct = (cl[i] / cl[i - 1] - 1) * 100
    ma5, ma20, ma60 = sma(cl, i, 5), sma(cl, i, 20), sma(cl, i, 60)
    avg5 = sum(vo[i - 5:i]) / 5 if i >= 5 else 0
    vr = vo[i] / avg5 if avg5 > 0 else None
    high20 = max(hi[i - 19:i + 1])
    nh = cl[i] >= high20
    r20 = (cl[i] / cl[i - 21] - 1) * 100 if i >= 21 else 0
    r60 = (cl[i] / cl[i - 61] - 1) * 100
    bull = ma5 > ma20 > ma60
    vol_up = bool(vr and vr > 2.0 and pct >= 0)
    yang = bool(nh and pct >= 0)
    rs = bool(r20 > 15 and r60 > 5)
    comps = [k for k, ok in (("多头排列", bull), ("相对强度高", rs), ("20日新高", nh),
                             ("放量上涨", vol_up), ("阳线突破", yang)) if ok]
    tr, atr = atr_series(bars[:i + 1], 14)
    atr_pct = (atr[i] / px * 100) if atr and atr[i] else None
    pdi, mdi, adx = adx_series(bars[:i + 1], 14)
    mfi = mfi_series(bars[:i + 1], 14)[i]
    tp20 = sum((bars[k][3] + bars[k][4] + bars[k][2]) / 3 * bars[k][5] for k in range(i - 19, i + 1))
    v20 = sum(bars[k][5] for k in range(i - 19, i + 1))
    vwap20 = (tp20 / v20) if v20 > 0 else None
    vwap_bias = (px / vwap20 - 1) * 100 if vwap20 else None
    dhigh20 = max(b[3] for b in bars[i - 20:i]) if i >= 20 else None
    donch = (px > dhigh20) if dhigh20 else None
    return {
        "pct": pct, "vr": vr, "comps": len(comps), "c": px,
        "adx": adx[i], "pdi": pdi[i], "mdi": mdi[i], "atr_pct": atr_pct,
        "mfi": mfi, "vwap_bias": vwap_bias, "donch": donch,
        "obv": obv_trend(bars, i), "r20": r20, "r60": r60,
        "dd60": (px / max(cl[i - 59:i + 1]) - 1) * 100,
        "nh": nh, "bull": bull,
    }


def stats(xs):
    if not xs:
        return "n=0"
    return "n=%3d 均值%+6.2f%% 中位%+6.2f%% 胜率%5.1f%%" % (
        len(xs), st.mean(xs), st.median(xs), sum(1 for x in xs if x > 0) / len(xs) * 100)


def main():
    data = {}
    for code, obj in CACHE.items():
        b = clean(obj.get("bars") or [])
        if len(b) >= 90:
            data[code] = b
    print("样本：%d 只（cn %d / us %d）" % (
        len(data), sum(1 for k in data if not k.startswith("us")), sum(1 for k in data if k.startswith("us"))))
    # 每只标的的最后 30 根交易日
    print("截止日：", sorted({b[-1][0] for b in data.values()}))
    events = []
    for code, bars in data.items():
        n = len(bars)
        for i in range(max(65, n - 30), n - 6):        # 信号日，之后至少 5 根
            f = features(bars, i)
            if not f:
                continue
            fwd5 = (bars[i + 5][2] / bars[i][2] - 1) * 100
            mkt = "us" if code.startswith("us") else "cn"
            events.append((mkt, bars[i][0], code, f, fwd5))
    # 同市场同日基准
    bm = defaultdict(list)
    for mkt, d, code, f, fwd5 in events:
        bm[(mkt, d)].append(fwd5)
    bench = {k: st.mean(v) for k, v in bm.items()}
    print("信号日样本（每只最近约 24 个交易日）：%d 条" % len(events))
    print("基线（全部信号日）：", stats([e[4] for e in events]),
          "| 超额", stats([e[4] - bench[(e[0], e[1])] for e in events]))

    base = [e for e in events if e[3]["comps"] >= 2]
    print("\n== 技术面候选（R1 可算 5 项命中 ≥2，相当于原门槛的 delta 达标近似）：%d 条" % len(base))
    print("  候选基线        ", stats([e[4] for e in base]),
          "| 超额", stats([e[4] - bench[(e[0], e[1])] for e in base]))
    for tag, cond in [
        ("A1 ADX≥25", lambda f: f["adx"] is not None and f["adx"] >= 25),
        ("A2 ADX≥25 且 +DI>−DI", lambda f: f["adx"] is not None and f["adx"] >= 25 and f["pdi"] > f["mdi"] + 1),
        ("A3 ADX<18(震荡)", lambda f: f["adx"] is not None and f["adx"] < 18),
        ("B1 OBV rising", lambda f: f["obv"] == "rising"),
        ("B2 OBV falling(反向)", lambda f: f["obv"] == "falling"),
        ("C1 MFI 55~80", lambda f: f["mfi"] is not None and 55 <= f["mfi"] < 80),
        ("C2 MFI ≥80(超买)", lambda f: f["mfi"] is not None and f["mfi"] >= 80),
        ("D1 VWAP 乖离 0~5%", lambda f: f["vwap_bias"] is not None and 0 <= f["vwap_bias"] <= 5),
        ("D2 VWAP 乖离 <−2%", lambda f: f["vwap_bias"] is not None and f["vwap_bias"] < -2),
        ("E1 唐奇安20日突破(剔除当日)", lambda f: f["donch"] is True),
        ("F1 60日回撤 >−15%", lambda f: f["dd60"] > -15),
        ("F2 60日回撤 ≤−20%", lambda f: f["dd60"] <= -20),
        ("G1 ATR% ≤3(低波)", lambda f: f["atr_pct"] is not None and f["atr_pct"] <= 3),
        ("G2 ATR% >5(高波)", lambda f: f["atr_pct"] is not None and f["atr_pct"] > 5),
    ]:
        sub = [e for e in base if cond(e[3])]
        comp = [e for e in base if not cond(e[3])]
        print("  %-22s %s | 超额 %s" % (tag, stats([e[4] for e in sub]),
                                    stats([e[4] - bench[(e[0], e[1])] for e in sub])))
        print("  %-22s 对照(不满足) %s | 超额 %s" % ("", stats([e[4] for e in comp]),
                                           stats([e[4] - bench[(e[0], e[1])] for e in comp])))


if __name__ == "__main__":
    main()
