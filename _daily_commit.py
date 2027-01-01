#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""每日自动提交：拉三账户快照 → git add/commit → 合并 origin/main → push → 推送后校验同步。

用法:
  python _daily_commit.py              # 完整流程
  python _daily_commit.py --dry-run    # 只拉快照 + 看 diff，不提交不推送

合并冲突策略（2026-01-01 多机协作）：仅数据快照文件冲突时保留本地版本（本地是刚拉取的云端状态）；
其它任何代码冲突一律 git merge --abort 并报告冲突文件，不自动裁决代码，本地提交保留、不推送。
"""
import argparse
import datetime
import json
import os
import ssl
import subprocess
import sys
import urllib.request

from _file_lock import locked

BASE = "https://stock-sim-us.app.workbuddy.host"
SHARECODE = "6R7GBTHXQI"  # 2026-11-12 平台改版：所有请求必须带 sharecode，否则网关 403
ACCOUNTS = ["us", "cn_conservative", "cn_aggressive"]
ROOT = os.path.dirname(os.path.abspath(__file__))
SNAP = os.path.join(ROOT, "multi-market", "snapshot", "data-multi.snapshot.json")
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE


def git(*args, timeout=180):
    p = subprocess.run(["git"] + list(args), cwd=ROOT, capture_output=True,
                       text=True, encoding="utf-8", errors="ignore", timeout=timeout)
    return p.returncode, ((p.stdout or "") + (p.stderr or "")).strip()


SNAP_REL = os.path.relpath(SNAP, ROOT).replace("\\", "/")
# 只有「可从云端重新取回」的快照文件允许在合并冲突时保留本地版本
MERGE_KEEP_OURS = {SNAP_REL}


def merge_remote(branch="main"):
    """fetch 并把 origin/<branch> 合并进当前分支。返回 (ok, 说明)。"""
    code, out = git("fetch", "origin", branch, timeout=180)
    if code != 0:
        return False, "fetch 失败：%s" % (out.splitlines()[-1][:160] if out else "-")
    _, cnt = git("rev-list", "--left-right", "--count", "HEAD...origin/%s" % branch)
    try:
        ahead, behind = (int(x) for x in cnt.split())
    except ValueError:
        return False, "无法比较与 origin/%s 的差异：%s" % (branch, cnt[:120])
    if behind == 0:
        return True, "已是最新（本地领先远端 %d 个提交）" % ahead
    if ahead == 0:
        code, out = git("merge", "--ff-only", "origin/%s" % branch)
        if code == 0:
            return True, "快进 %d 个远端提交" % behind
        return False, "快进失败：%s" % (out.splitlines()[-1][:160] if out else "-")

    code, out = git("merge", "--no-edit", "origin/%s" % branch)
    if code == 0:
        return True, "已合并 origin/%s 的 %d 个远端提交" % (branch, behind)
    _, unmerged = git("-c", "core.quotepath=false", "diff", "--name-only", "--diff-filter=U")
    files = [f.strip() for f in unmerged.splitlines() if f.strip()]
    if files and all(f in MERGE_KEEP_OURS for f in files):
        for f in files:
            git("checkout", "--ours", "--", f)
            git("add", "--", f)
        code, out = git("commit", "--no-edit")
        if code == 0:
            return True, "已合并 origin/%s（%s 冲突，保留本地云端快照）" % (branch, "、".join(files))
        git("merge", "--abort")
        return False, "解决快照冲突后提交失败：%s" % (out.splitlines()[-1][:160] if out else "-")

    git("merge", "--abort")
    if files:
        return False, "代码冲突需人工处理：%s（已中止合并，本地提交保留）" % "、".join(files)
    return False, "git merge 失败：%s（已中止合并，本地提交保留）" % (out.splitlines()[-1][:160] if out else "-")


def sync_and_push(branch="main"):
    """合并远端 → 推送 → 推送后校验同步。假定本地修改已提交（或工作区干净）。返回 bool。"""
    pushed = False
    for i in range(1, 4):
        ok, msg = merge_remote(branch)
        print("同步远端：%s" % msg)
        if not ok:
            print("合并失败：本地提交已保留，未推送")
            return False
        _, ahead = git("rev-list", "--count", "origin/%s..HEAD" % branch)
        if ahead.strip() == "0":
            print("本地与 origin/%s 已一致，无需推送" % branch)
            pushed = True
            break
        code, out = git("push", "origin", branch, timeout=180)
        if code == 0:
            print("推送成功（第 %d 次）" % i)
            pushed = True
            break
        if "could not read Username" in out or "Authentication failed" in out:
            print("推送失败：凭据缺失（不是网络问题），需要配置 PAT / gh auth login")
            return False
        print("推送第 %d 次失败：%s" % (i, out.splitlines()[-1][:160] if out else "-"))
        # 失败可能是别的电脑刚推了新提交（非快进），下一轮会重新 fetch+合并后再推
    if not pushed:
        _, ahead = git("rev-list", "--count", "origin/%s..HEAD" % branch)
        print("推送失败，本地领先 origin/%s %s 个提交" % (branch, ahead.strip()))
        return False

    _, h = git("rev-parse", "--short", "HEAD")
    code, out = git("fetch", "origin", branch, timeout=180)
    if code != 0:
        print("推送完成；最终 fetch 校验失败（网络原因）：%s" % (out.splitlines()[-1][:160] if out else "-"))
        return True
    _, cnt = git("rev-list", "--left-right", "--count", "HEAD...origin/%s" % branch)
    if cnt.strip() == "0\t0":
        print("已同步最新代码：本地 %s = origin/%s（%s）" % (branch, branch, h.strip()))
    else:
        print("推送完成，但此刻与 origin/%s 有差异（领先/落后 %s）" % (branch, cnt.strip().replace("\t", "/")))
    return True


def fetch_states():
    data, ok, fail = {}, [], []
    for acc in ACCOUNTS:
        try:
            req = urllib.request.Request("%s/api/state?account=%s&sharecode=%s" % (BASE, acc, SHARECODE),
                                         headers={"User-Agent": "daily-commit/2.0"})
            with urllib.request.urlopen(req, timeout=60, context=CTX) as r:
                data[acc] = json.loads(r.read().decode("utf-8"))
            ok.append(acc)
        except Exception as e:
            fail.append("%s(%s)" % (acc, str(e)[:40]))
    # 失败账户保留旧快照，不写空对象
    if os.path.exists(SNAP):
        try:
            old = json.load(open(SNAP, encoding="utf-8"))
            for acc in ACCOUNTS:
                if acc not in data and acc in old:
                    data[acc] = old[acc]
        except Exception:
            pass
    return data, ok, fail


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    today = datetime.date.today().strftime("%Y-%m-%d")

    data, ok, fail = fetch_states()
    if data:
        os.makedirs(os.path.dirname(SNAP), exist_ok=True)
        with locked(SNAP, wait=120, who="_daily_commit"):
            with open(SNAP, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
    print("快照：成功 %s｜失败 %s｜写入 %s" % (
        ",".join(ok) or "无", ",".join(fail) or "无",
        ("%d 个账户 %.0fKB" % (len(data), os.path.getsize(SNAP) / 1024)) if os.path.exists(SNAP) else "未写入"))

    code, status = git("status", "--short")
    dirty = bool(status.strip())
    if dirty:
        lines = [l for l in status.splitlines() if l.strip()]
        print("待提交 %d 个文件：%s" % (len(lines), "、".join(l.split()[-1] for l in lines[:12])))
        if args.dry_run:
            print("dry-run，未提交未同步")
            return 0
    else:
        print("工作区干净，无需提交")
        if args.dry_run:
            print("dry-run，未同步")
            return 0

    with locked(os.path.join(ROOT, "_git"), wait=900, stale_s=1200, who="_daily_commit"):
        if dirty:
            git("add", "-A")
            code, out = git("commit", "-m", "chore: 每日自动提交 %s（含数据快照）" % today)
            if code != 0:
                print("提交失败：%s" % out[:300])
                return 1
            _, h = git("rev-parse", "--short", "HEAD")
            print("提交成功 %s" % h.strip())
        return 0 if sync_and_push() else 1


if __name__ == "__main__":
    sys.exit(main())
