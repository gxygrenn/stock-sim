import json, urllib.request

BASE = "https://stock-sim-us.app.workbuddy.host"
SC = "6R7GBTHXQI"
TARGET = "R-set-v33"
for acc in ("us", "cn_conservative", "cn_aggressive"):
    req = urllib.request.Request(BASE + "/api/config?account=%s&sharecode=%s" % (acc, SC),
                                 data=json.dumps({"config": {"ruleSetVersion": TARGET}}).encode(),
                                 headers={"Content-Type": "application/json", "User-Agent": "ruleset/1.0"})
    r = json.loads(urllib.request.urlopen(req, timeout=30).read())
    back = (r.get("config") or {}).get("ruleSetVersion")
    print(acc, "ok=%s back=%s" % (r.get("ok"), back))
