# -*- coding: utf-8 -*-
import json, sys
sys.path.insert(0, "multi-market")
sys.stdout.reconfigure(encoding="utf-8")
import server, sim_account as A

for acc in ("us", "cn_conservative", "cn_aggressive"):
    s = json.load(open("snap/2026-12-19/state_%s.json" % acc, encoding="utf-8"))
    server.set_account(acc)
    tr = sorted(s.get("trades") or [], key=lambda x: x.get("time", ""))
    cash = float(s.get("initCapital") or 0)
    shares = {}
    cost = {}
    real = 0.0
    fees = 0.0
    for t in tr:
        code, q, p = t["code"], int(t["qty"]), float(t["price"])
        amt = p * q
        if t["side"] == "买入":
            f = A.buy_fee(amt, s)
            cash -= amt + f
            fees += f
            shares[code] = shares.get(code, 0) + q
            cost[code] = (cost.get(code, 0.0) * (shares[code] - q) + amt + f) / shares[code]
        else:
            f = A.sell_fee(amt, s)
            c = cost.get(code, 0.0)
            cash += amt - f
            fees += f
            real += (p - c) * q - f
            shares[code] = shares.get(code, 0) - q
            if shares[code] <= 0:
                shares[code] = 0
                cost[code] = 0.0
    print(acc, "replay cash %.2f vs state %.2f (diff %.2f) | fees %.2f vs %.2f | real %.2f vs %.2f | trades %d first %s" % (
        cash, s["cash"], cash - s["cash"], fees, s["fees"], real, s["realized"], len(tr), tr[0]["time"] if tr else "-"))
