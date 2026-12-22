import json, time, urllib.request

BASE = "https://stock-sim-us.app.workbuddy.host"
SHARE = "6R7GBTHXQI"
for acc in ("us", "cn_conservative", "cn_aggressive"):
    s = None
    for i in range(6):
        try:
            req = urllib.request.Request("%s/api/state?account=%s&sharecode=%s&readOnly=1" % (BASE, acc, SHARE),
                                         headers={"User-Agent": "verify/1.0"})
            s = json.loads(urllib.request.urlopen(req, timeout=30).read())
            break
        except Exception as e:
            print(acc, "retry", i, repr(e)[:60])
            time.sleep(3)
    if s is None:
        continue
    pos = [h for h in s.get("holdings", []) if (h.get("shares") or 0) > 0]
    print(acc, "cash=%.2f pos=%d pending=%d ruleSet=%s" % (
        s.get("cash", 0), len(pos), len(s.get("pendingReview") or []), s.get("ruleSetVersion")))
print("features", json.dumps({k: v for k, v in (s.get("features") or {}).items() if k in (
    "zombieSeat", "usDaySession", "reviewSchema", "signalLedger", "reviewStats", "headroomBuffer", "recheck")}, ensure_ascii=False))
