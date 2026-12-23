# -*- coding: utf-8 -*-
"""轮次指纹与漂移检查（2026-12-20，借鉴 Vibe-Trading governance/manifest.py）。

问题：`ruleSetVersion`（R-set-v32）全靠手工升版，prompt 改了字没升版就污染归因
（R4「同票同日两套尺子」即同类事故的微观版）。
做法：manifest = 规则集版本 + prompt 文本 sha + 三账户 config sha + 关键脚本 sha。
**刻意不含时间戳**：同样的输入重复算得到同一个指纹，才能用 `diff` 定位到哪一段变了。
`--cycle` 每次写 `snap/manifest/latest.json` 与带时间戳副本；下次对比时：
  · ruleSetVersion 未变但 prompt / config / 脚本变了 → ⚠ 漂移报警；
  · ruleSetVersion 变了 → 正常升版，提示旧→新。

prompt 来源为本地备份 `_main_prompt_backup.txt`（没有该文件则 promptSha=None，只比其余项）；
config 取自本地最新快照 `snap/<最新日期>/state_*.json`（或传入 states）。

用法:
  python _manifest.py [--snap 2026-12-19] [--json] [--no-save]
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import sys

from _file_lock import locked

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.stdout.reconfigure(encoding="utf-8")
ACCOUNTS = ("us", "cn_conservative", "cn_aggressive")
SCRIPTS = ("_intraday.py", "_risk.py", "_param_guard.py", "_note_grounding.py",
           "multi-market/sim_review.py", "multi-market/sim_signals.py",
           "multi-market/sim_account.py")
PROMPT_FILE = "_main_prompt_backup.txt"


def _sha_file(path, n=12):
    try:
        h = hashlib.sha256(open(path, "rb").read()).hexdigest()
        return h[:n]
    except OSError:
        return None


def _canon(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _rule_version(root):
    p = os.path.join(root, "multi-market", "sim_review.py")
    try:
        m = re.search(r'RULE_SET_VERSION\s*=\s*"([^"]+)"', open(p, encoding="utf-8").read())
        if m:
            return m.group(1)
    except OSError:
        pass
    return None


def latest_snap_states(root=None):
    root = root or ROOT
    snap = os.path.join(root, "snap")
    try:
        days = sorted(d for d in os.listdir(snap)
                      if os.path.isfile(os.path.join(snap, d, "state_us.json")))
    except OSError:
        return {}
    if not days:
        return {}
    base = os.path.join(snap, days[-1])
    out = {}
    for acc in ACCOUNTS:
        try:
            out[acc] = json.load(open(os.path.join(base, "state_%s.json" % acc), encoding="utf-8"))
        except Exception:
            continue
    return out


def compute(root=None, states=None):
    root = root or ROOT
    base = latest_snap_states(root)
    if states:
        base.update({k: v for k, v in states.items() if v})
    states = base
    configs = {}
    for acc in sorted(states or {}):
        s = states.get(acc) or {}
        cf = s.get("config") or {}
        if cf:
            configs[acc] = hashlib.sha256(_canon(cf).encode("utf-8")).hexdigest()[:12]
    scripts = {}
    for rel in SCRIPTS:
        scripts[rel] = _sha_file(os.path.join(root, rel))
    rules = {
        "ruleSetVersion": _rule_version(root),
        "promptSha": _sha_file(os.path.join(root, PROMPT_FILE)),
    }
    m = {"rules": rules, "configs": configs, "scripts": scripts}
    m["fingerprint"] = hashlib.sha256(_canon(m).encode("utf-8")).hexdigest()[:16]
    return m


def diff(prev, cur):
    """返回 (升版说明或 None, 漂移列表)。漂移 = 同版本号下不该变的东西变了。"""
    pv = (prev.get("rules") or {}).get("ruleSetVersion")
    cv = (cur.get("rules") or {}).get("ruleSetVersion")
    changed = []
    if pv == cv:
        if (prev.get("rules") or {}).get("promptSha") != cur["rules"].get("promptSha"):
            changed.append("prompt")
        for acc in sorted(set(prev.get("configs") or {}) & set(cur.get("configs") or {})):
            if (prev.get("configs") or {}).get(acc) != cur["configs"].get(acc):
                changed.append("config:%s" % acc)
        for k in sorted(set(prev.get("scripts") or {}) | set(cur.get("scripts") or {})):
            a, b = (prev.get("scripts") or {}).get(k), cur["scripts"].get(k)
            if a != b:
                changed.append("script:%s(%s→%s)" % (k, a or "-", b or "-"))
    ver = ("规则集版本 %s → %s" % (pv, cv)) if pv and cv and pv != cv else None
    return ver, changed


def _prev_file(root):
    return os.path.join(root, "snap", "manifest", "latest.json")


def check(states=None, root=None, save=True, quiet=False):
    root = root or ROOT
    cur = compute(root, states)
    lines = []
    try:
        prev = json.load(open(_prev_file(root), encoding="utf-8"))
    except Exception:
        prev = None
    if prev:
        ver, changed = diff(prev, cur)
        if ver:
            lines.append("manifest：%s（已升版）" % ver)
        if changed:
            lines.append("⚠ manifest 漂移：ruleSetVersion 未升版但 %s 有变 → 改了口径请升版，否则归因新旧混算"
                         % "、".join(changed))
    if save:
        try:
            d = os.path.join(root, "snap", "manifest")
            os.makedirs(d, exist_ok=True)
            rec = dict(cur, at=datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            with locked(_prev_file(root), wait=60, who="_manifest"):
                if not prev or prev.get("fingerprint") != cur["fingerprint"]:
                    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3]
                    json.dump(rec, open(os.path.join(d, "%s.json" % stamp), "w", encoding="utf-8"),
                              ensure_ascii=False, indent=1)
                json.dump(rec, open(_prev_file(root), "w", encoding="utf-8"),
                          ensure_ascii=False, indent=1)
        except OSError as exc:
            lines.append("manifest 落盘失败：%s" % exc)
    if not quiet:
        rel = (cur["rules"].get("ruleSetVersion"), cur["rules"].get("promptSha"),
               cur["fingerprint"])
        print("manifest：%s｜prompt %s｜指纹 %s" % rel)
        for ln in lines:
            print(ln)
    return cur, lines


def main():
    ap = argparse.ArgumentParser(description="轮次指纹与漂移检查")
    ap.add_argument("--snap", default=None)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-save", action="store_true")
    a = ap.parse_args()
    states = None
    if a.snap:
        base = a.snap if os.path.isabs(a.snap) else os.path.join(ROOT, "snap", a.snap)
        states = {}
        for acc in ACCOUNTS:
            try:
                states[acc] = json.load(open(os.path.join(base, "state_%s.json" % acc), encoding="utf-8"))
            except Exception:
                pass
    cur, lines = check(states=states, save=not a.no_save, quiet=True)
    if a.json:
        print(json.dumps({"manifest": cur, "warnings": lines}, ensure_ascii=False, indent=1))
    else:
        print("manifest：%s｜prompt %s｜指纹 %s" % (
            cur["rules"].get("ruleSetVersion"), cur["rules"].get("promptSha"), cur["fingerprint"]))
        for ln in lines:
            print(ln)
    return 0


if __name__ == "__main__":
    sys.exit(main())
