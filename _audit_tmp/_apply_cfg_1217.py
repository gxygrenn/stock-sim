# -*- coding: utf-8 -*-
"""2026-12-17 退出参数落地：takeProfitPct 8→20、trailArmPct 5→0（A股两户）。"""
import json, ssl, urllib.request, os

BASE = "https://stock-sim-us.app.workbuddy.host"
SC = "6R7GBTHXQI"
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE


def req(path, payload=None):
    url = BASE + path + ("?sharecode=" + SC if "?" not in path else "&sharecode=" + SC)
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    r = urllib.request.Request(url, data=data, headers={"User-Agent": "cfg/1.0", "Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=60, context=CTX) as resp:
        return json.loads(resp.read().decode("utf-8", "ignore"))


CHANGES = {
    "cn_conservative": {"takeProfitPct": 20, "trailArmPct": 0},
    "cn_aggressive": {"takeProfitPct": 20, "trailArmPct": 0},
}
KEYS = ["takeProfitPct", "takeProfitSellFrac", "trailPct", "trailArmPct", "stopLossPct", "reReviewPct", "maxTotalPos"]
if os.environ.get("DRY") == "1":
    for a in CHANGES:
        c = req("/api/state?account=" + a)["config"]
        print(a, {k: c.get(k) for k in KEYS})
else:
    for a, ch in CHANGES.items():
        before = req("/api/state?account=" + a)["config"]
        r = req("/api/config?account=" + a, {"config": ch})
        after = req("/api/state?account=" + a)["config"]
        print(a, "ok=", r.get("ok"), {k: (before.get(k), after.get(k)) for k in KEYS})
