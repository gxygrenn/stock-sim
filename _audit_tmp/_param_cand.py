# -*- coding: utf-8 -*-
import sys
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, r"C:\Users\49928\WorkBuddy\2026-09-30-19-04-40\_audit_tmp")
import _param_grid as G


def ev(d, drop=()):
    out = {}
    for acc in ("cn_conservative", "cn_aggressive"):
        sel = [x for x in G.LOTS if x["acc"] == acc and x["name"] not in drop]
        out[acc] = G.score(d[acc], sel)
    return out


sets = {
    "S0 现值(8/0.5/5/5)": {"cn_conservative": (-6, 8, 0.5, 5, 5), "cn_aggressive": (-8, 8, 0.5, 5, 5)},
    "S1 旧值(8/1.0/+6/0)": {"cn_conservative": (-6, 8, 1.0, 5, 0), "cn_aggressive": (-8, 8, 1.0, 6, 0)},
    "S2 take12 arm0": {"cn_conservative": (-6, 12, 0.5, 5, 0), "cn_aggressive": (-8, 12, 0.5, 5, 0)},
    "S3 take15 arm0": {"cn_conservative": (-6, 15, 0.5, 5, 0), "cn_aggressive": (-8, 15, 0.5, 5, 0)},
    "S4 take20 arm0": {"cn_conservative": (-6, 20, 0.5, 5, 0), "cn_aggressive": (-8, 20, 0.5, 5, 0)},
    "S5 take20 trail8 arm0": {"cn_conservative": (-6, 20, 0.5, 8, 0), "cn_aggressive": (-8, 20, 0.5, 8, 0)},
    "S6 take20 trail6 arm0": {"cn_conservative": (-6, 20, 0.5, 6, 0), "cn_aggressive": (-8, 20, 0.5, 6, 0)},
    "S7 take20 arm5": {"cn_conservative": (-6, 20, 0.5, 5, 5), "cn_aggressive": (-8, 20, 0.5, 5, 5)},
    "S8 cnc20 cna15": {"cn_conservative": (-6, 20, 0.5, 5, 0), "cn_aggressive": (-8, 15, 0.5, 5, 0)},
}
for tag, d in sets.items():
    a = ev(d)
    b = ev(d, drop=("石头科技",))
    print("%-24s 全样本 cnc%+6.0f cna%+6.0f 合计%+6.0f | 剔除石头 cnc%+6.0f cna%+6.0f 合计%+6.0f" % (
        tag, a["cn_conservative"], a["cn_aggressive"], sum(a.values()),
        b["cn_conservative"], b["cn_aggressive"], sum(b.values())))
