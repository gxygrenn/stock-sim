# -*- coding: utf-8 -*-
def app(p, add):
    t = open(p, encoding="utf-8").read()
    if add.strip()[:20] in t:
        print("skip dup", p); return
    if not t.endswith("\n"):
        t += "\n"
    open(p, "w", encoding="utf-8", newline="\n").write(t + add)
    print("appended", p, len(t + add))

app("logs/2026-12-18-复盘审计日志.md", open("_audit_tmp/_audit_add_1218b.md", encoding="utf-8").read())
app(".workbuddy/memory/lessons-index.md", open("_audit_tmp/_lessons_add_1218c.md", encoding="utf-8").read())

p = r"C:\Users\49928\WorkBuddy\automation-2026-12-06-09-20-00\.workbuddy\memory\2026-12-18.md"
line = "- 17:15 用户「都按照这个方式办」：R41 落地 prompt（R24 双豁免 ret20>25% 失效，6 笔 T+5 -11.0%）；_intraday.py us 实时量比（实时行情 vol/(前5日均量×时间占比)）+ 业绩快讯/距20日高标注，测试 10/10；选股层财报跳空不改 delta，换手>12% 维持；未改服务端/业务数据。\n"
t = open(p, encoding="utf-8").read()
if "17:15 用户" not in t:
    open(p, "w", encoding="utf-8", newline="\n").write(t + line)
    print("daily appended")

q = r"C:\Users\49928\WorkBuddy\automation-2026-12-06-09-20-00\.workbuddy\memory\automations\542678ed-5003-44d4-b654-d39824b69531\memory.md"
ls = open(q, encoding="utf-8").read().split("\n")
for i, l in enumerate(ls):
    if l.startswith("- 2026-12-18 周五：三账户写入成功"):
        add = "；17:15 追加（用户授权第二类 4 项）：R41 落地（R24 双豁免 20日>25% 失效）；_intraday.py us 实时量比+业绩快讯/距20日高（测试10/10）；选股层财报跳空不改 delta；换手>12% 维持。"
        if "17:15 追加" not in l:
            ls[i] = l + add
        break
open(q, "w", encoding="utf-8", newline="\n").write("\n".join(ls))
print("memory updated")
