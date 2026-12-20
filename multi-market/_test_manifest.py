# -*- coding: utf-8 -*-
"""轮次指纹与漂移检查测试（_manifest.py，2026-12-20）。"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import _manifest as M

_p = _f = 0


def chk(name, cond, extra=""):
    global _p, _f
    if cond:
        _p += 1
        print("  PASS  %s" % name)
    else:
        _f += 1
        print("  FAIL  %s %s" % (name, extra))


root = tempfile.mkdtemp()
os.makedirs(os.path.join(root, "multi-market"))
os.makedirs(os.path.join(root, "snap", "2026-01-01"))
os.makedirs(os.path.join(root, "snap", "2026-01-02"))


def write(rel, text):
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "w", encoding="utf-8").write(text)


write("multi-market/sim_review.py", 'RULE_SET_VERSION = "R-set-v32"\n')
write("_intraday.py", "print(1)\n")
write("_main_prompt_backup.txt", "R1 规则文本 v1\n")
for d in ("2026-01-01", "2026-01-02"):
    write("snap/%s/state_us.json" % d, json.dumps({"config": {"buyPct": 20, "maxHold": 8}}))

m1 = M.compute(root=root)
m2 = M.compute(root=root)
chk("同输入两次计算指纹一致（不含时间戳）", m1["fingerprint"] == m2["fingerprint"], (m1, m2))
chk("config 取最新快照、按账户哈希", list(m1["configs"]) == ["us"]
    and len(m1["configs"]["us"]) == 12, m1["configs"])
chk("脚本哈希 12 位、缺文件为 None", len(m1["scripts"]["_intraday.py"]) == 12
    and m1["scripts"]["_risk.py"] is None, m1["scripts"])

cur, lines = M.check(root=root, save=True, quiet=True)
chk("首次无对比不报警", lines == [], lines)
d = os.path.join(root, "snap", "manifest")
chk("首次落 latest + 带时间戳副本", os.path.exists(os.path.join(d, "latest.json"))
    and len([x for x in os.listdir(d) if x != "latest.json"]) == 1, os.listdir(d))

# 同版本号下改脚本 → 漂移报警
write("_intraday.py", "print(2)\n")
cur, lines = M.check(root=root, save=True, quiet=True)
chk("同版本改脚本 → 漂移报警", any("漂移" in x and "_intraday.py" in x for x in lines), lines)
chk("指纹已变", json.load(open(os.path.join(d, "latest.json"), encoding="utf-8"))["fingerprint"]
    != m1["fingerprint"])
n_files = len([x for x in os.listdir(d) if x != "latest.json"])
chk("指纹变化才追加带时间戳副本", n_files == 2, n_files)

# 改 config → 漂移报 config:us
write("snap/2026-01-03/state_us.json", json.dumps({"config": {"buyPct": 25, "maxHold": 8}}))
cur, lines = M.check(root=root, save=True, quiet=True)
chk("改 config → 漂移报 config:us", any("config:us" in x for x in lines), lines)

# 升版 → 报升版、不再报漂移
write("multi-market/sim_review.py", 'RULE_SET_VERSION = "R-set-v33"\n')
cur, lines = M.check(root=root, save=True, quiet=True)
chk("升版提示、不报漂移", any("R-set-v32 → R-set-v33" in x for x in lines)
    and not any("漂移" in x for x in lines), lines)

# 无变化重复写 latest 不追加副本
n_before = len(os.listdir(d))
M.check(root=root, save=True, quiet=True)
chk("指纹未变不新增副本", len(os.listdir(d)) == n_before, os.listdir(d))

print("合计 PASS %d / FAIL %d" % (_p, _f))
sys.exit(1 if _f else 0)
