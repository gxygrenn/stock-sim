# -*- coding: utf-8 -*-
"""R41 在 12-18 晚间上线后的新样本验证（仅 us，12-18 17:12 ~ 12-19 08:55，1 个美股交易日）。"""
import json
import re
import sys
from collections import Counter, defaultdict

sys.stdout.reconfigure(encoding="utf-8")
ROOT = r"C:/Users/49928/WorkBuddy/2026-09-30-19-04-40"
K = json.load(open(ROOT + "/snap/kline_cache.json", encoding="utf-8"))
KM = {c.lower(): c for c in K}


def bars(c):
    k = KM.get(c.lower())
    return (K.get(k) or {}).get("bars") or [] if k else []


s = json.load(open(ROOT + "/snap/2026-12-19/state_us.json", encoding="utf-8"))
rw = [r for r in s["reviewLog"] if str(r.get("reviewedAt")) >= "2026-12-18 17:12:00"]
rows = []
for r in rw:
    code = r["code"]
    b = bars(code)
    px = float(r.get("priceAtReview") or 0)
    prior = [x for x in b if x[0] < "2026-12-18"]
    r20 = pct = None
    if len(prior) >= 20 and px:
        closes = [x[2] for x in prior] + [px]
        r20 = (closes[-1] / closes[-21] - 1) * 100
        pct = (px / prior[-1][2] - 1) * 100
    close = [x[2] for x in b if x[0] == "2026-12-18"]
    close = close[0] if close else None
    fwd = (close / px - 1) * 100 if (close and px) else None
    note = r.get("note") or ""
    rows.append({"ts": r["reviewedAt"], "code": code, "name": r.get("name"),
                 "verdict": r.get("verdict"), "px": px, "r20": r20, "pct": pct,
                 "close": close, "fwd": fwd,
                 "note_r41": ("R41" in note), "note": note})
print("post-R41 reviews:", len(rows), "distinct:", len(set(x["code"] for x in rows)))
by = defaultdict(list)
for x in rows:
    by[x["code"]].append(x)
print("%-9s %-6s %3s %-14s %-12s %-8s %-16s %s"
      % ("code", "name", "n", "verdicts", "r20range", "noteR41", "first_trigger", "fwd_to_1218_close"))
for code, xs in by.items():
    r20s = [x["r20"] for x in xs if x["r20"] is not None]
    fired = [x for x in xs if x["r20"] is not None and x["r20"] > 25]
    v = Counter(x["verdict"] for x in xs)
    if fired:
        first = fired[0]
        print("%-9s %-6s %3d %-14s %-12s %-8s %-16s %s"
              % (code, xs[0]["name"], len(xs), str(dict(v)),
                 "%.1f~%.1f" % (min(r20s), max(r20s)),
                 "%d/%d" % (sum(1 for x in xs if x["note_r41"]), len(xs)),
                 first["ts"][11:16] + "@" + str(first["px"]),
                 "%+.2f%%" % first["fwd"] if first["fwd"] is not None else "NA"))
    else:
        print("%-9s %-6s %3d %-14s %-12s %-8s %-16s %s"
              % (code, xs[0]["name"], len(xs), str(dict(v)),
                 ("%.1f~%.1f" % (min(r20s), max(r20s))) if r20s else "无日K",
                 "%d/%d" % (sum(1 for x in xs if x["note_r41"]), len(xs)), "-", "-"))

pre = [x for x in rows if x["ts"] < "2026-12-19 05:00:00" and x["r20"] is not None and x["r20"] > 25]
print("pre-close R41 rows:", len(pre), "stocks:", sorted(set(x["code"] for x in pre)))
if pre:
    fs = [x["fwd"] for x in pre if x["fwd"] is not None]
    print("  mean fwd to 12-18 close %.2f%% (win %d / lose %d / flat %d)"
          % (sum(fs) / len(fs), sum(1 for v in fs if v > 0), sum(1 for v in fs if v < 0),
             sum(1 for v in fs if v == 0)))
levels = {}
for x in pre:
    levels.setdefault((x["code"], x["px"]), x)
print("distinct (code, price) triggers:", len(levels))
for k, x in sorted(levels.items(), key=lambda kv: kv[1]["ts"]):
    print("   %s %-8s px=%7.2f r20=%5.1f%% fwd_to_close=%+.2f%% verdict=%s"
          % (x["ts"][5:16], x["code"], x["px"], x["r20"], x["fwd"], x["verdict"]))
buys = [x for x in rows if str(x["verdict"]).upper() == "BUY"]
print("BUY post-R41:", [(x["ts"], x["code"], x["px"],
                         round(x["r20"], 1) if x["r20"] is not None else None,
                         round(x["fwd"], 2) if x["fwd"] is not None else None) for x in buys])
json.dump(rows, open(ROOT + "/_audit_tmp/r41_post_result.json", "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
