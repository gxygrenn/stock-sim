import json, os, time, urllib.request, datetime

BASE = "https://stock-sim-us.app.workbuddy.host"
SHARE = "6R7GBTHXQI"
ts = datetime.datetime.now().strftime("%Y-%m-%d-%H%M")
d = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backup", ts)
os.makedirs(d, exist_ok=True)
for acc in ("us", "cn_conservative", "cn_aggressive"):
    ok = False
    for i in range(4):
        try:
            req = urllib.request.Request("%s/api/state?account=%s&sharecode=%s" % (BASE, acc, SHARE),
                                         headers={"User-Agent": "backup/1.0"})
            raw = urllib.request.urlopen(req, timeout=30).read()
            s = json.loads(raw)
            with open(os.path.join(d, "state_%s.json" % acc), "w", encoding="utf-8") as f:
                json.dump(s, f, ensure_ascii=False)
            pos = [h for h in s.get("holdings", []) if (h.get("shares") or 0) > 0]
            print(acc, "ok cash=%.2f pos=%d reviewed=%d" % (s.get("cash", 0), len(pos), len(s.get("reviewed", {}))))
            ok = True
            break
        except Exception as e:
            print(acc, "retry", i, repr(e)[:80])
            time.sleep(2)
    if not ok:
        print(acc, "FAILED")
print("DIR", d)
