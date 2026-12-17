# -*- coding: utf-8 -*-
import os, glob, json, time

base = os.path.join(os.path.expanduser("~"), ".workbuddy", "projects",
                    "c-Users-49928-WorkBuddy-automation-2026-11-28-14-39-30",
                    "42592b90-c9c1-436e-b958-7c327cc3a314", "tool-results")
tgt = open(r"C:\Users\49928\WorkBuddy\2026-09-30-19-04-40\_audit_tmp\main_prompt_1217.txt", encoding="utf-8").read()
now = time.time()
hit = None
for f in sorted(glob.glob(os.path.join(base, "*")), key=os.path.getmtime):
    if now - os.path.getmtime(f) > 600:
        continue
    raw = open(f, encoding="utf-8", errors="ignore").read()
    if "R10 止盈" in raw and '"automation"' in raw[:3000]:
        try:
            p = json.loads(raw)["automation"]["prompt"]
            if len(p) > 30000:
                hit = (os.path.basename(f), len(p), p == tgt)
        except Exception:
            pass
print(hit)
if hit and not hit[2]:
    raw = open(os.path.join(base, hit[0]), encoding="utf-8").read()
    p = json.loads(raw)["automation"]["prompt"]
    for i, (a, b) in enumerate(zip(p, tgt)):
        if a != b:
            print("diff at", i, repr(p[i - 25:i + 25]), "|", repr(tgt[i - 25:i + 25]))
            break
