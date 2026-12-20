# -*- coding: utf-8 -*-
import json, sys, time
sys.path.insert(0, ".")
import _param_guard as G
states = {a: json.load(open("snap/2026-12-19/state_%s.json" % a, encoding="utf-8"))
          for a in ("us", "cn_conservative", "cn_aggressive")}
t0 = time.time()
rep = G.evaluate({"us": {"takeProfitPct": 12}, "cn_conservative": {"takeProfitPct": 18},
                  "cn_aggressive": {"takeProfitPct": 18}}, states=states)
print(G.brief(rep))
for a, r in rep["accounts"].items():
    print(" ", a, "episodes", r.get("episodes"), "train", r.get("train"), "holdout", r.get("holdout"), "cutoff", r.get("cutoff"))
print("elapsed %.1fs" % (time.time() - t0))
