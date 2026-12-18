# -*- coding: utf-8 -*-
"""2026-12-18 追加验证：R24 豁免收紧 / 换手过热禁买 / 财报跳空 / 美股量比缺失。
只读取快照与腾讯日K，不写业务数据。"""
import glob, json, os, sys, datetime, re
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
        try:
            _kc[code] = S.fetch_kline(code, 400)
        except Exception as e:
            _kc[code] = []
    return _kc[code]

def session_date(acc, ts):
    t = datetime.datetime.strptime(ts[:19], "%Y-%m-%d %H:%M:%S")
    if acc == "us":
        t = t - datetime.timedelta(hours=13)
    return t.strftime("%Y-%m-%d")

def fwd(acc, code, ts, base):
    sd = session_date(acc, ts)
    kl = bars(code)
    fut = [b for b in kl if b[0] > sd]
    out = {}
    for n in (1, 3, 5, 10):
        if len(fut) >= n and base:
            out["T+%d" % n] = round((fut[n - 1][2] / base - 1) * 100, 1)
    return sd, out

print("=== A. R24 豁免样本（note 含 `R24豁免:` 且非 veto 或 BUY） ===")
rows = []
for (acc, ts, code, verdict, base), r in sorted(seen.items(), key=lambda x: str(x[0][1])):
    note = str(r.get("note") or "")
    m = r.get("metrics") or {}
    if "R24豁免:" not in note:
        continue
    ret20 = m.get("ret20")
    sd, fw = fwd(acc, code, ts, base)
    rows.append((ts, acc, r.get("name"), code, verdict, base, ret20, m.get("pct"), m.get("volRatio"), fw, note[:90]))
for x in rows:
    print(x[0][:16], x[1], x[2], x[4], "价", x[5], "20日", x[6], "日", x[7], "量比", x[8], x[9])
print("count", len(rows))
hi = [x for x in rows if (x[6] or 0) > 25]
print("ret20>25 样本:", len(hi))
for x in hi:
    print("  >25:", x[0][:16], x[1], x[2], x[4], "ret20", x[6], x[9])

print("\n=== B. 换手过热禁买（cnc 信号层 block） ===")
blk = {}
for f in sorted(glob.glob(os.path.join(ROOT, "snap", "2026-1*", "raw_cn_conservative.json"))):
    day = os.path.basename(os.path.dirname(f))
    d = json.load(open(f, encoding="utf-8"))
    st = d.get("state", {})
    for code, sig in (st.get("signals") or {}).items():
        notes = " ".join(sig.get("notes") or [])
        if "过热禁买" in notes:
            blk.setdefault((day, code), (sig.get("delta"), notes[:80], (st.get("poolQuote") or {}).get(code, {}).get("turn")))
print("blocked rows", len(blk))
for (day, code), (delta, notes, turn) in sorted(blk.items())[:20]:
    kl = bars(code)
    sd = day
    cur = [b for b in kl if b[0] <= sd]
    fw = {}
    if cur:
        base = cur[-1][2]
        fut = [b for b in kl if b[0] > sd]
        for n in (1, 3, 5):
            if len(fut) >= n:
                fw["T+%d" % n] = round((fut[n - 1][2] / base - 1) * 100, 1)
    print(" ", day, code, "delta", delta, "turn", turn, "|", notes[:40], fw)

print("\n=== C. us 评审量比缺失比例 ===")
miss = tot = 0
for (acc, ts, code, verdict, base), r in seen.items():
    if acc != "us":
        continue
    if not str(ts or "").startswith("2026-12"):
        continue
    m = r.get("metrics") or {}
    if m.get("volRatio") is None:
        miss += 1
    tot += 1
print("us 12月记录", tot, "volRatio为空的", miss)
