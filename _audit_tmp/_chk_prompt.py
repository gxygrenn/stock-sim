# -*- coding: utf-8 -*-
import glob, os, json
base = r"C:\Users\49928\.workbuddy\projects\c-Users-49928-WorkBuddy-automation-2026-11-28-14-39-30\42592b90-c9c1-436e-b958-7c327cc3a314\tool-results"
files = sorted(glob.glob(base + r"\*"), key=os.path.getmtime)
p = None
for f in reversed(files):
    try:
        d = json.load(open(f, encoding="utf-8"))
        if isinstance(d, dict) and d.get("mode") == "update" and d.get("automation"):
            p = d["automation"]["prompt"]; break
    except Exception:
        pass
tgt = open(r"C:/Users/49928/WorkBuddy/2026-09-30-19-04-40/_audit_tmp/main_prompt_new.txt", encoding="utf-8").read()
print("stored", len(p), "local", len(tgt))
diffs = [(i, a, b) for i, (a, b) in enumerate(zip(p, tgt)) if a != b]
print("n diff", len(diffs))
for i, a, b in diffs[:10]:
    print(i, repr(a), ord(a), "|", repr(b), ord(b))
    print("  stored ctx:", repr(p[max(0, i - 20):i + 20]))
    print("  local  ctx:", repr(tgt[max(0, i - 20):i + 20]))
