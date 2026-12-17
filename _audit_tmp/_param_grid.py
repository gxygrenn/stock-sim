# -*- coding: utf-8 -*-
"""最近一个月买入批次 × 退出规则参数网格回测（只读，不改线上参数）。

口径：
  - 样本 = 2026-11-17 ~ 2026-12-17 两 A 股账户每一笔 BUY 成交（按批次独立计），
    日K（腾讯前复权）走 2026-12-17 收盘。
  - 只替换退出规则（stopLossPct / takeProfitPct / takeProfitSellFrac /
    trailPct / trailArmPct），买入时点与实际买入价不变；不模拟盘中人为 SELL。
  - 日内顺序不可知，保守处理：先判止损（最低价触及），再判止盈（最高价触及），
    收盘判移动止盈（峰值用盘中最高价近似）。
  - 未计手续费，各参数组同一口径。
"""
import json, sys, itertools
sys.stdout.reconfigure(encoding="utf-8")

KLC = json.load(open(r"C:\Users\49928\WorkBuddy\2026-09-30-19-04-40\_audit_tmp\kl_cache.json"))
START = "2026-11-17"


def lots():
    out = []
    for acc in ("cn_conservative", "cn_aggressive"):
        s = json.load(open(r"C:\Users\49928\WorkBuddy\2026-09-30-19-04-40\_audit_tmp\state_%s.json" % acc, encoding="utf-8"))
        for t in sorted(s["trades"], key=lambda x: x["time"]):
            if t["side"] != "买入" or t["time"][:10] < START:
                continue
            code = t["code"].lower()
            if code not in KLC:
                continue
            out.append({"acc": acc, "code": code, "name": t["name"], "date": t["time"][:10],
                        "qty": int(t["qty"]), "px": float(t["price"]),
                        "bars": [tuple(b) for b in KLC[code] if b[0] >= t["time"][:10]]})
    # 当前持仓里在窗口前买入、窗口内仍持有的，用首笔可见买入不足；从略
    return out


LOTS = lots()


def sim(lot, stop, take, frac, trail, arm):
    """返回该买入批次的盈亏（元）与退出方式。"""
    cost, qty = lot["px"], lot["qty"]
    rem = float(qty)
    cash = 0.0
    peak = cost
    tp_done = False
    stop_p, tp_p = cost * (1 + stop / 100.0), cost * (1 + take / 100.0)
    bars = lot["bars"]
    for i, b in enumerate(bars):
        if i == 0:
            # 买入当日：只记录峰值，不按当日K线判卖出（买入价已是盘中成交价）
            peak = max(peak, b[3])
            continue
        d, o, c, h, l = b[0], b[1], b[2], b[3], b[4]
        if l <= stop_p:                      # 止损：最低价触及，跳空按开盘
            fill = min(o, stop_p)
            cash += rem * fill
            rem = 0.0
            return cash - qty * cost, "止损"
        if not tp_done and h >= tp_p:        # 目标止盈：最高价触及，按目标价成交
            sell = rem if frac >= 0.999 else max(1.0, round(rem * frac))
            sell = min(sell, rem)
            cash += sell * tp_p
            rem -= sell
            tp_done = True
            if rem <= 0:
                return cash - qty * cost, "止盈清仓"
        peak = max(peak, h)
        peak_pnl = (peak - cost) / cost * 100.0
        if rem > 0 and (c > cost or (arm > 0 and peak_pnl >= arm)) and c <= peak * (1 - trail / 100.0):
            cash += rem * c
            rem = 0.0
            return cash - qty * cost, ("止盈后移止" if tp_done else "移止")
    if rem > 0 and bars:
        cash += rem * bars[-1][2]
    return cash - qty * cost, ("期末持有" if not tp_done else "半仓+持有")


def score(params, subset):
    return sum(sim(x, *params)[0] for x in subset)


def run(accs, label):
    sel = [x for x in LOTS if x["acc"] in accs]
    print("\n===== %s：%d 个买入批次 =====" % (label, len(sel)))
    cur = {"cn_conservative": (-6, 8, 0.5, 5, 5), "cn_aggressive": (-8, 8, 0.5, 5, 5)}
    old = {"cn_conservative": (-6, 8, 1.0, 5, 0), "cn_aggressive": (-8, 8, 1.0, 6, 0)}
    if len(accs) == 1:
        a = list(accs)[0]
        print("当前参数%+8.0f 元 | 12-16 前旧参数%+8.0f 元" % (score(cur[a], sel), score(old[a], sel)))
    # 网格
    rows = []
    for stop in (-4, -5, -6, -7, -8, -10):
        for take in (6, 8, 10, 12, 15, 20):
            for frac in (0.5, 1.0):
                for trail in (4, 5, 6, 8, 10):
                    for arm in (0, 3, 5, 8):
                        p = (stop, take, frac, trail, arm)
                        rows.append((score(p, sel), p))
    rows.sort(reverse=True)
    print("Top 12 参数组（stop/take/frac/trail/arm → 合计盈亏）：")
    for sc, p in rows[:12]:
        print("  %+8.0f 元  stop%-3d take%-3d frac%.1f trail%-2d arm%-2d" % ((sc,) + p))
    # 各维度边缘：按单参数取最优时其他维度的均值表现
    print("边际最优（固定其余取中位常用值时）:")
    for idx, name, cands in [(0, "stop", (-4, -5, -6, -7, -8, -10)),
                             (1, "take", (6, 8, 10, 12, 15, 20)),
                             (2, "frac", (0.5, 1.0)),
                             (3, "trail", (4, 5, 6, 8, 10)),
                             (4, "arm", (0, 3, 5, 8))]:
        agg = {}
        for sc, p in rows:
            agg.setdefault(p[idx], [0, 0])
            agg[p[idx]][0] += sc
            agg[p[idx]][1] += 1
        s = " ".join("%s=%s:%+.0f" % (name, v, agg[v][0] / agg[v][1]) for v in cands)
        print("  " + s)
    return rows


if __name__ == "__main__":
    print("买入批次：cnc %d, cna %d" % (sum(1 for x in LOTS if x["acc"] == "cn_conservative"),
                                     sum(1 for x in LOTS if x["acc"] == "cn_aggressive")))
    run(["cn_conservative"], "cn_conservative")
    run(["cn_aggressive"], "cn_aggressive")
    run(["cn_conservative", "cn_aggressive"], "两账户合并")
