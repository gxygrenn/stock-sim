# -*- coding: utf-8 -*-
"""2027-01-01 两周例行参数复核回测（只读）：最近约20个交易日买入批次 + 腾讯前复权日K重放。
参数顺序 (stop, take, frac, trail, arm, loseCut)。加入 loseCut（每批持仓触发一次减半50%）。"""
import json, sys, os, itertools
sys.stdout.reconfigure(encoding='utf-8')
os.environ['NO_PROXY'] = '*'
os.environ['no_proxy'] = '*'
ROOT = r'C:\Users\49928\WorkBuddy\2026-09-30-19-04-40'
sys.path.insert(0, ROOT + r'\multi-market')
import server

START = '2026-12-03'  # 12-03~12-31 共21个A股交易日，约1个月/20交易日窗口
CACHE_P = ROOT + r'\_audit_tmp\kl_cache_0101.json'
cache = json.load(open(CACHE_P, encoding='utf-8')) if os.path.exists(CACHE_P) else {}

lots = {'cn_conservative': [], 'cn_aggressive': [], 'us': []}
for acc in lots:
    st = json.load(open(f'{ROOT}/snap/2027-01-01/state_{acc}.json', encoding='utf-8'))
    for t in sorted(st['trades'], key=lambda x: x['time']):
        if t['side'] != '买入' or t['time'][:10] < START:
            continue
        code = t['code']
        if code not in cache:
            try:
                cache[code] = server.fetch_kline(code, 70)
            except Exception as e:
                print('K线失败', code, e)
                continue
        qty = int(t.get('qty') or t.get('shares'))
        bars = [tuple(b[:5]) for b in cache[code] if b[0] >= t['time'][:10]]
        if bars:
            lots[acc].append({'code': code, 'name': t['name'], 'time': t['time'][:16], 'qty': qty, 'px': float(t['price']), 'bars': bars})
json.dump(cache, open(CACHE_P, 'w', encoding='utf-8'))

print({k: len(v) for k, v in lots.items()}, 'window start', START)
print('last bar dates sample:', {a: lots[a][-1]['bars'][-1][0] if lots[a] else None for a in lots})


def sim(lot, p):
    stop, take, frac, trail, arm, lc = p
    cost, qty = lot['px'], lot['qty']
    rem, cash = float(qty), 0.0
    peak, tp_done, lc_done = cost, False, False
    stop_p = cost * (1 + stop / 100.0)
    tp_p = cost * (1 + take / 100.0)
    lc_p = cost * (1 + lc / 100.0) if lc < 0 else None
    bars = lot['bars']
    for i, b in enumerate(bars):
        if i == 0:
            peak = max(peak, b[3])
            continue
        d, o, c, h, l = b[0], b[1], b[2], b[3], b[4]
        if l <= stop_p:
            cash += rem * min(o, stop_p); rem = 0.0
            return cash - qty * cost, '止损'
        peak = max(peak, b[3])
        peak_pnl = (peak - cost) / cost * 100.0
        if rem > 0 and (c > cost or (arm > 0 and peak_pnl >= arm)) and c <= peak * (1 - trail / 100.0):
            cash += rem * c; rem = 0.0
            return cash - qty * cost, '移止'
        if lc_p is not None and not lc_done and l <= lc_p:
            sell = max(1.0, int(rem * 0.5))
            sell = min(sell, rem)
            cash += sell * min(o, lc_p); rem -= sell
            lc_done = True
            if rem <= 0:
                return cash - qty * cost, '浮亏减半清'
        if not tp_done and h >= tp_p:
            sell = rem if frac >= 0.999 else max(1.0, round(rem * frac))
            sell = min(sell, rem)
            cash += sell * tp_p; rem -= sell
            tp_done = True
            if rem <= 0:
                return cash - qty * cost, '止盈清仓'
    if rem > 0 and bars:
        cash += rem * bars[-1][2]
    return cash - qty * cost, ('期末持有' if not tp_done else '半仓+持有')


def total(acc, p, ls=None):
    ls = ls if ls is not None else lots[acc]
    return round(sum(sim(x, p)[0] for x in ls), 2)

CUR = {
    'cn_conservative': (-6, 20, 0.5, 5, 0, 0),
    'cn_aggressive': (-8, 20, 0.5, 5, 0, 0),
    'us': (-6, 8, 1.0, 5, 4, -2),
}
OLD = {
    'cn_conservative': (-6, 8, 0.5, 5, 5, 0),
    'cn_aggressive': (-8, 8, 0.5, 5, 5, 0),
    'us': (-6, 8, 0.5, 5, 0, 0),
}

print('\n=== 当前组 vs 旧组 ===')
for a in lots:
    print(a, 'cur', CUR[a], total(a, CUR[a]), 'old', OLD[a], total(a, OLD[a]))

# A股网格（stop 固定各户现值，loseCut=0）
for a in ['cn_conservative', 'cn_aggressive']:
    stop = CUR[a][0]
    rows = []
    for take in (12, 15, 20, 25, 30):
        for frac in (0.5, 1.0):
            for trail in (4, 5, 6, 8):
                for arm in (0, 3, 5):
                    p = (stop, take, frac, trail, arm, 0)
                    rows.append((total(a, p), p))
    rows.sort(reverse=True)
    print(f'\n=== {a} top10 ===')
    for sc, p in rows[:10]:
        # 稳健性：剔除该组内最大盈利批次后的盈亏；前半段 vs 后半段
        vals = [(sim(x, p)[0], x['name']) for x in lots[a]]
        best_v = max(v for v, _ in vals)
        ex_best = round(sc - best_v, 2)
        h1 = total(a, p, [x for x in lots[a] if x['time'][:10] <= '2026-12-16'])
        h2 = total(a, p, [x for x in lots[a] if x['time'][:10] > '2026-12-16'])
        print(f'{sc:8.0f} p={p} 剔最佳={ex_best:8.0f} 前半={h1:8.0f} 后半={h2:8.0f}')
    # 邻域稳定性（当前组附近只动1参数）
    print(f'--- {a} 单参数邻域（相对当前组）---')
    base = CUR[a]
    for idx, cand_vals in [(1, (15, 18, 20, 22, 25)), (3, (4, 5, 6)), (4, (0, 2, 3))]:
        line = []
        for v in cand_vals:
            q = list(base); q[idx] = v
            line.append(f'{v}:{total(a, tuple(q)):.0f}')
        print(' ', 'take' if idx == 1 else ('trail' if idx == 3 else 'arm'), ' '.join(line))

# us 网格：固定 take/frac/trail/arm/stop 当前值，先看 loseCut 单参数；再联合 stop 与 loseCut
print('\n=== us loseCut 单参数扫描（其余=当前组）===')
for lc in (0, -1.5, -2, -2.5, -3, -3.5, -4, -5, -6):
    p = (-6, 8, 1.0, 5, 4, lc)
    sc = total('us', p)
    vals = [(sim(x, p)[0], x['name']) for x in lots['us']]
    ex_best = round(sc - max(v for v, _ in vals), 2)
    h1 = total('us', p, [x for x in lots['us'] if x['time'][:10] <= '2026-12-16'])
    h2 = total('us', p, [x for x in lots['us'] if x['time'][:10] > '2026-12-16'])
    print(f'lc={lc:4.1f} 总盈亏={sc:8.0f} 剔最佳={ex_best:8.0f} 前半={h1:8.0f} 后半={h2:8.0f}')

rows = []
for stop in (-5, -6, -7, -8):
    for take in (6, 8, 10, 12, 15):
        for frac in (0.5, 1.0):
            for trail in (4, 5, 6):
                for arm in (0, 4):
                    for lc in (-2, -3, -4, 0):
                        p = (stop, take, frac, trail, arm, lc)
                        rows.append((total('us', p), p))
rows.sort(reverse=True)
print('\n=== us 全网格 top12（稳健性）===')
for sc, p in rows[:12]:
    vals = [(sim(x, p)[0], x['name']) for x in lots['us']]
    ex_best = round(sc - max(v for v, _ in vals), 2)
    h1 = total('us', p, [x for x in lots['us'] if x['time'][:10] <= '2026-12-16'])
    h2 = total('us', p, [x for x in lots['us'] if x['time'][:10] > '2026-12-16'])
    print(f'{sc:8.0f} p={p} 剔最佳={ex_best:8.0f} 前半={h1:8.0f} 后半={h2:8.0f}')

# 逐笔展示 loseCut 差异样本
print('\n=== us 当前 loseCut=-2 vs loseCut=-3 / 0 各批次盈亏明细 ===')
for x in lots['us']:
    v2 = sim(x, (-6, 8, 1.0, 5, 4, -2))
    v3 = sim(x, (-6, 8, 1.0, 5, 4, -3))
    v0 = sim(x, (-6, 8, 1.0, 5, 4, 0))
    if abs(v2[0] - v0[0]) > 0.01 or abs(v3[0] - v0[0]) > 0.01:
        print(f"{x['time']} {x['name']} qty{x['qty']}@{x['px']}: lc-2 {v2[0]:.1f}({v2[1]}) | lc-3 {v3[0]:.1f}({v3[1]}) | lc0 {v0[0]:.1f}({v0[1]})")
