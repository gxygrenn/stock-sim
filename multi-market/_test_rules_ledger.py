# -*- coding: utf-8 -*-
"""规则台账来源隔离测试（_rules_ledger.py，2026-12-20）。"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import _rules_ledger as L

_p = _f = 0


def chk(name, cond, extra=""):
    global _p, _f
    if cond:
        _p += 1
        print("  PASS  %s" % name)
    else:
        _f += 1
        print("  FAIL  %s %s" % (name, extra))


tmp = tempfile.mkdtemp()
L.LEDGER = os.path.join(tmp, "ledger.json")


def prompt(rule1_body):
    return ("- **R1 强势分量计数（2026-10-28 生效）**\n"
            "  · 触发条件：delta 门槛与强势分量逐项计数。%s\n"
            "  · 来源证据：某次误杀。\n"
            "- **R2 无快讯不双否（2026-10-29 生效）**\n"
            "  · 触发条件：缺快讯不得与技术面叠加构成双重否决。\n") % rule1_body


p1 = os.path.join(tmp, "v1.txt")
p2 = os.path.join(tmp, "v2.txt")
open(p1, "w", encoding="utf-8").write(prompt("原阈值 2.5。"))
open(p2, "w", encoding="utf-8").write(prompt("新阈值 3.0。"))

led1 = L.build(p1, 180)
r1 = led1["rules"]["R1"]
chk("新规则默认 origin=user 且有 content_sha", r1["origin"] == "user" and len(r1["content_sha"]) == 12, r1)
chk("首次 build 无 pending", not r1.get("pending_supersede"))
json.dump(led1, open(L.LEDGER, "w", encoding="utf-8"), ensure_ascii=False)

led2 = L.build(p2, 180)
r1b = led2["rules"]["R1"]
chk("user 规则内容变了不自动覆盖（标题保留旧的）", r1b["title"] == r1["title"]
    and r1b["content_sha"] == r1["content_sha"], r1b)
chk("新内容进 pending_supersede、sha 不同", r1b["pending_supersede"]["content_sha"]
    != r1["content_sha"] and "新阈值" in json.dumps(r1b["pending_supersede"], ensure_ascii=False), r1b)
chk("history 记 content_changed 事件", any(h.get("event") == "content_changed"
    and h.get("rule") == "R1" for h in led2["history"]), led2["history"])
chk("未变的 R2 不产生 pending", not led2["rules"]["R2"].get("pending_supersede"))

# 重复 build 不重复记 history
led2b = L.build(p2, 180)
n = len([h for h in led2b["history"] if h.get("rule") == "R1" and h.get("event") == "content_changed"])
chk("同一变更重复 build 不重复记 history", n == 1, n)

# 接受到旧内容上：--accept
led3 = L.accept_supersede(json.loads(json.dumps(led2b)), "R1")
r1c = led3["rules"]["R1"]
chk("accept 后内容换新", r1c["title"] == r1b["pending_supersede"]["title"]
    and r1c["content_sha"] == r1b["pending_supersede"]["content_sha"], r1c)
chk("accept 后 pending_supersede 已清除", not r1c.get("pending_supersede"))
chk("accept 记 supersede_accepted 事件", any(h.get("event") == "supersede_accepted"
    and h.get("rule") == "R1" for h in led3["history"]), led3["history"])
chk("accept 默认仍为 user", r1c["origin"] == "user", r1c)

# auto 来源：内容变了直接随 prompt 更新
led4 = json.loads(json.dumps(led1))
led4["rules"]["R1"]["origin"] = "auto"
json.dump(led4, open(L.LEDGER, "w", encoding="utf-8"), ensure_ascii=False)
led5 = L.build(p2, 180)
r1d = led5["rules"]["R1"]
chk("auto 规则变化直接更新、无 pending", not r1d.get("pending_supersede")
    and r1d["content_sha"] != r1["content_sha"]
    and r1d["content_sha"] in json.dumps(r1d, ensure_ascii=False), r1d)
chk("auto 更新也记 content_changed", any(h.get("event") == "content_changed"
    and h.get("origin") == "auto" for h in led5["history"]), led5["history"])

# --as-auto
led6 = L.accept_supersede(json.loads(json.dumps(led2b)), "R1", as_auto=True)
chk("--as-auto 接受后来源转 auto", led6["rules"]["R1"]["origin"] == "auto", led6["rules"]["R1"])

print("合计 PASS %d / FAIL %d" % (_p, _f))
sys.exit(1 if _f else 0)
