# -*- coding: utf-8 -*-
"""R24 豁免收紧 / 换手过热禁买 / 财报跳空 精确分组统计。"""
import glob, json, os, sys, datetime, statistics as stt
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "multi-market"))
import server as S

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
seen = {}
for f in sorted(glob.glob(os.path.join(ROOT, "snap", "2026-1*", "raw_*.json"))):
    try:
        d = json.load(open(f, encoding="utf-8"))
    except Exception:
        continue
    st = d.get("state", {})
    acc = st.get("account") or os.path.basename(f)[4:-5]
    for r in (st.get("reviewLog") or []):
        k = (acc, r.get("reviewedAt"), r.get("code"), r.get("verdict"), r.get("priceAtReview"))
        seen[k] = r

_kc = {}
def bars(code):
    if code not in _kc:
        try: _kc[code] = S.fetch_kline(code, 400)
        except Exception: _kc[code] = []
    return _kc[code]

def session_date(acc, ts):
    t = datetime.datetime.strptime(ts[:19], "%Y-%m-%d %H:%M:%S")
    if acc == "us":
        t -= datetime.timedelta(hours=13)
    return t.strftime("%Y-%m-%d")

def ret20_at(acc, code, ts, fallback=None):
    sd = session_date(acc, ts)
    kl = bars(code)
    hist = [b for b in kl if b[0] <= sd]
    if len(hist) >= 21:
        return round((hist[-1][2] / hist[-21][2] - 1) * 100, 1)
    return fallback

def fw(acc, code, ts, base):
    sd = session_date(acc, ts)
    fut = [b for b in bars(code) if b[0] > sd]
    out = {}
    for n in (1, 3, 5):
        if len(fut) >= n and base:
            out[n] = round((fut[n - 1][2] / base - 1) * 100, 1)
    return sd, out

print("=== A. R24 豁免 BUY 样本（按评审时 20 日涨幅分组） ===")
grp = {">25": [], "<=25": []}
for (acc, ts, code, verdict, base), r in sorted(seen.items(), key=lambda x: str(x[0][1])):
    if verdict != "BUY":
        continue
    note = str(r.get("note") or "")
    rules = json.dumps(r.get("rules") or "", ensure_ascii=False) + json.dumps(r.get("exempt") or "", ensure_ascii=False)
    if "R24豁免" not in note and "R24豁免" not in rules:
        continue
    m = r.get("metrics") or {}
    r20 = ret20_at(acc, code, ts, m.get("ret20"))
    sd, f = fw(acc, code, ts, base)
    g = ">25" if (r20 or 0) > 25 else "<=25"
    grp[g].append((ts[:16], acc, r.get("name"), code, base, r20, f, (r.get("outcome") or "")[:30]))
for g, rows in grp.items():
    print("--", g, "n=", len(rows))
    for x in rows:
        print("   ", x[0], x[1], x[2], "价", x[4], "20日", x[5], "T:", x[6], x[7])
    for n in (1, 3, 5):
        vals = [x[6][n] for x in rows if n in x[6]]
        if vals:
            print("   T+%d 平均 %+.1f%% 胜率 %.0f%% (n=%d)" % (n, sum(vals)/len(vals), 100.0*sum(1 for v in vals if v > 0)/len(vals), len(vals)))

print("\n=== B. 换手过热禁买：按换手分组的前瞻收益（cnc 快照 signals） ===")
# 每日每票只取一次
blocks = {}
allowed = {}
for f in sorted(glob.glob(os.path.join(ROOT, "snap", "2026-1*", "raw_cn_conservative.json"))):
    day = os.path.basename(os.path.dirname(f))
    d = json.load(open(f, encoding="utf-8"))
    st = d["state"]
    pq = st.get("poolQuote") or {}
    for code, sig in (st.get("signals") or {}).items():
        notes = " ".join(sig.get("notes") or [])
        if "过热禁买" in notes:
            blocks[(day, code)] = sig.get("delta")
        elif "估值过滤" in notes or True:
            # 未被换手拦的池内票（delta>=2 才有入选可能）
            if (sig.get("delta") or 0) >= 2 and not sig.get("block"):
                allowed[(day, code)] = sig.get("delta")
def bucket_stat(dct, name):
    by = {}
    for (day, code) in dct:
        kl = bars(code)
        hist = [b for b in kl if b[0] <= day]
        fut = [b for b in kl if b[0] > day]
        if not hist or len(fut) < 5:
            continue
        r5 = (fut[4][2] / hist[-1][2] - 1) * 100
        r1 = (fut[0][2] / hist[-1][2] - 1) * 100
        by.setdefault(day, []).append((r1, r5))
    allr = [x for v in by.values() for x in v]
    if allr:
        print(" ", name, "n=", len(allr), "T+1均 %.2f%% 胜率 %.0f%% | T+5均 %.2f%% 胜率 %.0f%%" % (
            sum(x[0] for x in allr)/len(allr), 100.0*sum(1 for x in allr if x[0] > 0)/len(allr),
            sum(x[1] for x in allr)/len(allr), 100.0*sum(1 for x in allr if x[1] > 0)/len(allr)))
bucket_stat(blocks, "换手>12被拦")
bucket_stat(allowed, "池内delta>=2未拦")
# 东信和平
for day in ("2026-12-16",):
    for code in ("sz002017",):
        kl = bars(code)
        print(" 东信和平 12-16 收", [b for b in kl if b[0] == day][-1][2] if [b for b in kl if b[0] == day] else None,
              "12-18 收", [b for b in kl if b[0] == "2026-12-18"][-1][2] if [b for b in kl if b[0] == "2026-12-18"] else None)

print("\n=== C. 快讯/财报类 HOLD 误杀样本（note 含 财报/业绩超预期） ===")
hits = {}
for (acc, ts, code, verdict, base), r in sorted(seen.items(), key=lambda x: str(x[0][1])):
    note = str(r.get("note") or "")
    if verdict == "HOLD" and ("财报" in note or "业绩超预期" in note) and "R24" not in note[:20]:
        k = (acc, ts[:10], code)
        if k in hits:
            continue
        sd, f = fw(acc, code, ts, base)
        hits[k] = (ts[:16], acc, r.get("name"), base, f, note[:110])
print("n=", len(hits))
for k, v in sorted(hits.items(), key=lambda x: x[1][0]):
    print("   ", v[0], v[1], v[2], "价", v[3], "T:", v[4], "|", v[5])
