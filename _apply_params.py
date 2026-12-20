# -*- coding: utf-8 -*-
"""参数自助落地（2026-12-17 用户授权）：收盘复盘评估参数后经本脚本写回 /api/config。

用法:
  python _apply_params.py <changes.json> [--dry] [--no-guard]
changes.json:
  {"_reason": "一句话依据（≥8字）", "cn_aggressive": {"takeProfitPct": 15}, ...}

护栏（2026-12-20，借鉴 Vibe-Trading Research Lab）：落地前自动跑 `_param_guard.evaluate(changes)`
——训练段/留出段 holdout 隔离 + 下一开盘成交 + 成本压力（费用×2、滑点 10bps）。
  · verdict=fail → **拒绝写回**（退出码 2）；确需绕过用 `--no-guard`（仍会写入日志）。
  · verdict=insufficient（留出样本 <3 笔）或护栏取数失败 → 告警但放行，日志记 guard 状态。
约束: 只允许 BOUNDS 白名单内的键且落在闭区间内；写后回读校验；每次变更追加 _param_changes.log。
shortcut: 白名单内 8 个退出/仓位参数、单账户整体覆盖写；新增参数需手工加 BOUNDS。
"""
import json, os, ssl, sys, time, urllib.request

BASE = "https://stock-sim-us.app.workbuddy.host"
SC = "6R7GBTHXQI"
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE

ACCOUNTS = ("us", "cn_conservative", "cn_aggressive")
BOUNDS = {
    "stopLossPct": (-15.0, -3.0),
    "takeProfitPct": (5.0, 60.0),
    "takeProfitSellFrac": (0.2, 1.0),
    "trailPct": (3.0, 15.0),
    "trailArmPct": (0.0, 10.0),
    "reReviewPct": (-15.0, 0.0),
    "maxTotalPos": (50.0, 98.0),
    "loseCutPct": (-10.0, 0.0),
}
LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_param_changes.log")


def req(path, payload=None):
    url = BASE + path + ("?sharecode=" + SC if "?" not in path else "&sharecode=" + SC)
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    r = urllib.request.Request(url, data=data, headers={"User-Agent": "cfg/1.0", "Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=60, context=CTX) as resp:
        return json.loads(resp.read().decode("utf-8", "ignore"))


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def main():
    args = sys.argv[1:]
    dry = "--dry" in args
    no_guard = "--no-guard" in args
    args = [a for a in args if a not in ("--dry", "--no-guard")]
    if len(args) != 1:
        print("用法: python _apply_params.py <changes.json> [--dry]")
        return 2
    ch = json.load(open(args[0], encoding="utf-8"))
    reason = str(ch.pop("_reason", ch.pop("reason", ""))).strip()
    if len(reason) < 8:
        print("拒绝：缺少调整依据 _reason（≥8字）")
        return 2
    bad = False
    for acc, kv in ch.items():
        if acc not in ACCOUNTS:
            print("拒绝：未知账户", acc)
            bad = True
            continue
        if not isinstance(kv, dict) or not kv:
            print("拒绝：空变更", acc)
            bad = True
            continue
        for k, v in kv.items():
            if k not in BOUNDS:
                print("拒绝：参数不在白名单", k)
                bad = True
                continue
            lo, hi = BOUNDS[k]
            if not is_num(v) or not (lo <= float(v) <= hi):
                print("拒绝：越界 %s %s=%r 允许 [%s, %s]" % (acc, k, v, lo, hi))
                bad = True
    if bad:
        return 2

    # ---- 防过拟合护栏（2026-12-20）：holdout + 成本压力；fail 拒写，取数失败仅告警 ----
    guard = {"verdict": "skipped", "reason": "no-guard"}
    if not no_guard:
        try:
            import _param_guard
            g = _param_guard.evaluate(ch)
            guard = {"verdict": g.get("verdict"), "reason": g.get("reason"),
                     "sha": (g.get("planSha256") or "")[:16],
                     "trainMeanDelta": g.get("trainMeanDelta"),
                     "holdoutMeanDelta": g.get("holdoutMeanDelta"),
                     "stressHoldoutMeanDelta": g.get("stressHoldoutMeanDelta"),
                     "holdoutN": g.get("holdoutN")}
            print("参数护栏:", _param_guard.brief(g))
        except Exception as exc:
            guard = {"verdict": "unavailable", "reason": str(exc)[:120]}
            print("参数护栏取数失败（不阻断，已记日志）:", guard["reason"])
        if guard["verdict"] == "fail":
            print("拒绝：未通过 holdout/成本压力护栏（%s）。如确需强制，用 --no-guard。" % guard["reason"])
            return 2

    rc = 0
    for acc, kv in ch.items():
        before = req("/api/state?account=" + acc)["config"]
        diff = {k: (before.get(k), v) for k, v in kv.items() if before.get(k) != v}
        if not diff:
            print(acc, "无需变更（已是目标值）")
            continue
        print(acc, "变更", {k: "%s→%s" % v for k, v in diff.items()})
        if dry:
            continue
        r = req("/api/config?account=" + acc, {"config": kv})
        after = req("/api/state?account=" + acc)["config"]
        mism = {k: (after.get(k), v) for k, v in kv.items() if after.get(k) != v}
        other = [k for k in after if k not in kv and after.get(k) != before.get(k)]
        print(acc, "写入 ok=%s 回读%s%s" % (
            r.get("ok"), "一致" if not mism else "不一致 %s" % mism,
            "" if not other else " ⚠其他键同时变化: %s" % {k: (before.get(k), after.get(k)) for k in other}))
        try:
            import _audit_chain
            _audit_chain.append_line(LOG, "param_change", {
                "time": time.strftime("%Y-%m-%d %H:%M:%S"), "account": acc,
                "changes": {k: [before.get(k), v] for k, v in diff.items()},
                "otherKeysChanged": other, "reason": reason, "dry": dry, "guard": guard,
            })
        except Exception as exc:      # 哈希链损坏时不往坏链上续写，退回普通追加并告警
            print("⚠ 审计链不可用（%s），本条以纯文本追加" % str(exc)[:80])
            with open(LOG, "a", encoding="utf-8") as fp:
                fp.write(json.dumps({
                    "time": time.strftime("%Y-%m-%d %H:%M:%S"), "account": acc,
                    "changes": {k: [before.get(k), v] for k, v in diff.items()},
                    "otherKeysChanged": other, "reason": reason, "dry": dry, "guard": guard,
                }, ensure_ascii=False) + "\n")
        if mism:
            rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
