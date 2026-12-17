# -*- coding: utf-8 -*-
import json, re
src = r"C:\Users\49928\.workbuddy\projects\c-Users-49928-WorkBuddy-automation-2026-11-28-14-39-30\42592b90-c9c1-436e-b958-7c327cc3a314\tool-results\call_00_zly8yWd0GpTzD3Ly9G6C3603-1b9d71dd.txt"
p = json.load(open(src, encoding="utf-8"))["automation"]["prompt"]
open(r"C:\Users\49928\WorkBuddy\2026-09-30-19-04-40\_audit_tmp\main_prompt_1217_now.txt", "w", encoding="utf-8").write(p)
print(len(p))
for m in re.finditer(r"只出建议|逐项拍板|不改动任何交易", p):
    print(m.start(), repr(p[max(0, m.start() - 60):m.start() + 60]))
