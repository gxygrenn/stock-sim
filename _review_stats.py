#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""评审命中率 + 被否误杀归因（2026-12-08，自动版）。

为什么要有它：
  过去「被否误杀归因」靠收盘复盘人工翻 reviewLog 与日志；改 R 门槛（3→2.5、12%→16%）
  之后新旧口径还混在一起统计。现在服务端把每条结论（含 HOLD/avoid）落 signalLedger，
  按前向日K做幂等后验评估，本脚本只做两件事：
    ① POST /api/signal_outcomes 触发评估（取价发网络请求，故显式触发、不挂后台）；
    ② GET  /api/review_stats     按 ruleSet 分桶打印，样本不足只报计数。

用法:
  python _review_stats.py                        # 三账户全跑
  python _review_stats.py --accounts us
  python _review_stats.py --rule-set R-set-v32 --horizon 5 --min-sample 30
  python _review_stats.py --no-eval              # 只看统计，不触发评估
"""
import argparse
import json
import ssl
import sys
import urllib.error
import urllib.request

BASE = "https://stock-sim-us.app.workbuddy.host"
SHARECODE = "6R7GBTHXQI"
ALL = ["us", "cn_conservative", "cn_aggressive"]
LABEL = {"us": "美股", "cn_conservative": "A股稳健", "cn_aggressive": "A股激进"}

CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE


def _url(path):
    return BASE + path + ("&" if "?" in path else "?") + "sharecode=" + SHARECODE


def call(path, payload=None, timeout=120):
    data = None
    hdr = {"User-Agent": "review-stats/1.0"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        hdr["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(_url(path), data=data, headers=hdr,
                                 method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
            body = r.read().decode("utf-8", "ignore")
            try:
                return r.status, json.loads(body)
            except Exception:
                return r.status, body[:200]
    except urllib.error.HTTPError as e:
        return e.code, (e.read().decode("utf-8", "ignore")[:160] or "")
    except Exception as e:
        return 0, str(e)[:160]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--accounts", default=",".join(ALL))
    ap.add_argument("--rule-set", default=None)
    ap.add_argument("--horizon", type=int, default=5)
    ap.add_argument("--min-sample", type=int, default=None)
    ap.add_argument("--no-eval", action="store_true")
    args = ap.parse_args()
    accs = [a.strip() for a in args.accounts.split(",") if a.strip() in ALL]
    if not accs:
        print("账户名必须是 us / cn_conservative / cn_aggressive")
        return 1

    for acc in accs:
        print("\n[%s] %s" % (acc, LABEL.get(acc, acc)))
        if not args.no_eval:
            st, res = call("/api/signal_outcomes?account=%s" % acc, {})
            if st != 200 or not isinstance(res, dict):
                print("  评估触发失败 %s %s" % (st, str(res)[:80]))
            else:
                r = res.get("result") or {}
                print("  后验评估：扫描 %s｜完成 %s｜待补数据 %s｜跳过 %s｜取数异常 %s（%s）" % (
                    r.get("scanned"), r.get("evaluated"), r.get("unable"),
                    r.get("skipped"), r.get("errors"), r.get("engineVersion")))
        q = "/api/review_stats?account=%s&horizon=%d" % (acc, args.horizon)
        if args.rule_set:
            q += "&ruleSet=%s" % args.rule_set
        if args.min_sample:
            q += "&minSample=%d" % args.min_sample
        st, s = call(q)
        if st != 200 or not isinstance(s, dict):
            print("  统计取数失败 %s %s" % (st, str(s)[:80]))
            continue
        ms = s.get("minSample")
        print("  台账 %s 条｜最小样本 %s｜前向 %s 根 bar" % (s.get("total"), ms, s.get("horizon")))
        for title, key in (("按动作", "byAction"), ("按方向", "byType")):
            buckets = s.get(key) or {}
            if not buckets:
                continue
            print("  %s：" % title)
            for k in sorted(buckets):
                b = buckets[k]
                if b.get("insufficient"):
                    print("    %-22s 样本不足（%d/%d）命中%s 未中%s 中性%s 无法评估%s" % (
                        k, (b.get("hit") or 0) + (b.get("miss") or 0), ms,
                        b.get("hit"), b.get("miss"), b.get("neutral"), b.get("unable")))
                else:
                    print("    %-22s 命中率 %s%%（命中%s/未中%s）均收益 %s%%｜无法评估 %s" % (
                        k, b.get("hitRate"), b.get("hit"), b.get("miss"),
                        b.get("avgRet"), b.get("unable")))
        vc = s.get("vetoCost") or {}
        if vc.get("total"):
            if vc.get("insufficient"):
                print("  误杀归因：买入候选被否 %s 条，已评估 %s 条——样本不足 %s，只报计数（错失≥+3%%：%s 次 / 躲过≤-3%%：%s 次）"
                      % (vc.get("total"), vc.get("evaluated"), ms,
                         vc.get("missedGainCount"), vc.get("missedLossCount")))
            else:
                print("  误杀归因：买入候选被否 %s 条，已评估 %s 条，平均后续 %s%%｜错失≥+3%%：%s 次 / 躲过≤-3%%：%s 次"
                      % (vc.get("total"), vc.get("evaluated"), vc.get("avgRet"),
                         vc.get("missedGainCount"), vc.get("missedLossCount")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
