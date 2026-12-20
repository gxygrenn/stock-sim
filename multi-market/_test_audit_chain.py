# -*- coding: utf-8 -*-
"""哈希链审计测试（_audit_chain.py，2026-12-20）。"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import _audit_chain as C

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
p = os.path.join(tmp, "log.jsonl")
chk("空文件视作完整", C.verify(p)[0] is True)
a = C.append_line(p, "review", {"account": "us", "code": "usAAPL", "verdict": "BUY"})
b = C.append_line(p, "review", {"account": "us", "code": "usMSFT", "verdict": "HOLD"})
chk("seq 从 1 递增、prev 串联", a["_chain"]["seq"] == 1 and b["_chain"]["seq"] == 2
    and b["_chain"]["prev"] == a["_chain"]["hash"] and a["_chain"]["prev"] == C.GENESIS, (a, b))
ok, n, bad, why = C.verify(p)
chk("两条链完整通过", ok and n == 2 and bad == -1, (ok, n, why))

# 篡改第 1 行 verdict → 校验在坏行停下
lines = open(p, encoding="utf-8").read().splitlines()
r0 = json.loads(lines[0])
r0["verdict"] = "SELL"
lines[0] = json.dumps(r0, ensure_ascii=False)
open(p, "w", encoding="utf-8").write("\n".join(lines) + "\n")
ok, n, bad, why = C.verify(p)
chk("改字段后校验失败且定位到第 0 行", (not ok) and bad == 0 and "hash" in why, (ok, bad, why))
try:
    C.append_line(p, "review", {"x": 1})
    raised = False
except C.ChainError:
    raised = True
chk("链损坏时拒绝继续追加", raised)

# 删一行 → prev 断裂
p2 = os.path.join(tmp, "log2.jsonl")
C.append_line(p2, "k", {"i": 1})
C.append_line(p2, "k", {"i": 2})
C.append_line(p2, "k", {"i": 3})
rows = open(p2, encoding="utf-8").read().splitlines()
open(p2, "w", encoding="utf-8").write(rows[0] + "\n" + rows[2] + "\n")
ok, n, bad, why = C.verify(p2)
chk("删中间行 → prev/seq 断裂", (not ok) and bad == 1, (ok, bad, why))

# 旧格式行（无 _chain）允许在链开始前存在
p3 = os.path.join(tmp, "legacy.jsonl")
open(p3, "w", encoding="utf-8").write(json.dumps({"old": 1}) + "\n")
c = C.append_line(p3, "k", {"i": 9})
ok, n, bad, why = C.verify(p3)
chk("旧格式前缀兼容、链从 seq=1 起", ok and n == 1 and c["_chain"]["seq"] == 1, (ok, n, why))

print("合计 PASS %d / FAIL %d" % (_p, _f))
sys.exit(1 if _f else 0)
