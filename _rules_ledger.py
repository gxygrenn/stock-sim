# -*- coding: utf-8 -*-
"""规则生命周期台账（2026-12-10 新增）。

借鉴 tradermonty/claude-trading-skills 的 approved-rules ledger：给每条 R 规则
一个显式状态（active / superseded / retired）、生效日、复核到期日与 append-only
变更历史。

为什么需要：R1~R33 是一条**只增不减**的 prompt 追加链——没有任何机制让一条规则
退役，也没有机制发现「这条已经被后来的规则覆盖了」。33 条里有些（如 R13 的
「当日跌幅 >=3%」）可能已被 R14/R18 覆盖，但没人会知道。

台账只做三件事：
  1. 从 prompt 里抽出每条规则的编号/标题/生效日/修订次数/触发条件/来源证据；
  2. 按 --review-days 算复核到期日，标记已到期与高频修订（改过 >=2 次）的规则；
  3. 用触发条件文本相似度找出疑似重叠的规则对，供人工判断是否退役。

纪律：只读 prompt 文本 + 只写本地 _rules_ledger.json。不改 prompt、不改服务端、
不改任何交易参数。状态变更必须显式 --set-status，默认一律 active。
"""
import argparse
import datetime
import difflib
import hashlib
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_PROMPT = os.path.join(HERE, "_main_prompt_backup.txt")
LEDGER = os.path.join(HERE, "_rules_ledger.json")
REVIEW_DAYS = 180
OVERLAP_THRESHOLD = 0.55

HEAD_RE = re.compile(r"^- \*\*R(\d+)\s*(.+?)\*\*", re.M)
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _parse_prompt(path):
    text = open(path, encoding="utf-8").read()
    entries = {}
    matches = list(HEAD_RE.finditer(text))
    for i, m in enumerate(matches):
        num = int(m.group(1))
        head = m.group(2).strip()
        body_start = m.end()
        body_end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[body_start:body_end]

        meta = ""
        mm = re.search(r"（(.+?)）\s*[:：]?\s*$", head)
        if mm:
            meta = mm.group(1)
            title = head[:mm.start()].strip()
        else:
            title = head
        title = title.strip("：: ")

        dates = DATE_RE.findall(meta) or DATE_RE.findall(head)
        trig = ""
        mt = re.search(r"·\s*触发条件[：:](.+?)(?=\n\s*·|\n\s*$)", body, re.S)
        if mt:
            trig = " ".join(mt.group(1).split())
        ev = ""
        me = re.search(r"·\s*来源证据[：:](.+?)(?=\n\s*·|\n\s*$)", body, re.S)
        if me:
            ev = " ".join(me.group(1).split())

        entries[num] = {
            "rule": "R%d" % num,
            "title": title,
            "meta": meta,
            "effective_date": dates[0] if dates else None,
            "amendment_dates": sorted(set(dates)),
            "amendment_count": len(set(dates)),
            "trigger": trig[:400],
            "evidence": ev[:400],
            # 2026-12-20（借鉴 Vibe-Trading memory/store.py 的 source 隔离）：内容指纹
            "content_sha": hashlib.sha1(
                " ".join((title + " " + body).split()).encode("utf-8")
            ).hexdigest()[:12],
        }
    return entries, text


def _overlaps(entries):
    pairs = []
    keys = sorted(entries)
    for a in range(len(keys)):
        for b in range(a + 1, len(keys)):
            ea, eb = entries[keys[a]], entries[keys[b]]
            ta, tb = ea.get("trigger") or "", eb.get("trigger") or ""
            if len(ta) < 20 or len(tb) < 20:
                continue
            r = difflib.SequenceMatcher(None, ta, tb).ratio()
            if r >= OVERLAP_THRESHOLD:
                pairs.append({"a": ea["rule"], "b": eb["rule"], "similarity": round(r, 3)})
    return sorted(pairs, key=lambda x: -x["similarity"])


def load_ledger():
    if os.path.exists(LEDGER):
        try:
            return json.load(open(LEDGER, encoding="utf-8"))
        except Exception:
            return None
    return None


def build(prompt_path, review_days, as_of=None):
    entries, text = _parse_prompt(prompt_path)
    today = as_of or datetime.date.today()
    old = load_ledger() or {"rules": {}, "history": []}
    rules = {}
    hist = list(old.get("history") or [])
    seen_changes = {(h.get("rule"), h.get("new_sha")) for h in hist
                    if h.get("event") == "content_changed"}
    for num, e in sorted(entries.items()):
        prev = (old.get("rules") or {}).get(e["rule"]) or {}
        origin = prev.get("origin") or "user"           # user=人工规则，auto=收盘复盘自动落地
        eff = e["effective_date"]
        review_after = None
        if eff:
            try:
                review_after = (datetime.date.fromisoformat(eff)
                                + datetime.timedelta(days=review_days)).isoformat()
            except ValueError:
                review_after = None
        status = prev.get("status") or "active"
        review_due = bool(review_after and today.isoformat() > review_after and status == "active")
        changed = bool(prev.get("content_sha") and prev.get("content_sha") != e["content_sha"])
        if changed and (e["rule"], e["content_sha"]) not in seen_changes:
            hist.append({"at": datetime.datetime.now().isoformat(timespec="seconds"),
                         "event": "content_changed", "rule": e["rule"], "origin": origin,
                         "old_sha": prev.get("content_sha"), "new_sha": e["content_sha"]})
            seen_changes.add((e["rule"], e["content_sha"]))
        if changed and origin == "user":
            # 人工条目不自动覆盖：保留旧内容，新内容进 pending_supersede，待 --accept 显式接受
            cur = dict(prev)
            cur.update({"status": status, "review_after": review_after, "review_due": review_due})
            ps = dict(e, detected_at=today.isoformat())
            cur["pending_supersede"] = ps
            rules[e["rule"]] = cur
            continue
        rules[e["rule"]] = dict(e, **{
            "origin": origin,
            "content_sha": e["content_sha"],
            "status": status,
            "status_reason": prev.get("status_reason") or "初始导入",
            "review_after": review_after,
            "review_due": review_due,
            "high_amendment": e["amendment_count"] >= 2,
        })
    return {
        "schema_version": "1.1",
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "source_file": os.path.basename(prompt_path),
        "source_len": len(text),
        "source_sha1": hashlib.sha1(text.encode("utf-8")).hexdigest()[:12],
        "review_days": review_days,
        "as_of": today.isoformat(),
        "rules": rules,
        "overlaps": _overlaps(entries),
        "history": hist,
    }


def accept_supersede(led, rule, as_auto=False):
    """人工接受一条 pending_supersede（--as-auto 则把来源改成 auto，以后随 prompt 自动更新）。"""
    cur = led["rules"].get(rule)
    if not cur:
        raise SystemExit("台账里没有 %s" % rule)
    ps = cur.get("pending_supersede")
    if not ps:
        raise SystemExit("%s 没有待接受的规则变更" % rule)
    new = {k: v for k, v in ps.items() if k != "detected_at"}
    new.update({
        "origin": "auto" if as_auto else (cur.get("origin") or "user"),
        "content_sha": ps.get("content_sha"),
        "status": cur.get("status") or "active",
        "status_reason": cur.get("status_reason") or "",
        "review_after": cur.get("review_after"),
        "review_due": cur.get("review_due"),
        "high_amendment": (ps.get("amendment_count") or 0) >= 2,
    })
    led["rules"][rule] = new
    led.setdefault("history", []).append({
        "at": datetime.datetime.now().isoformat(timespec="seconds"),
        "event": "supersede_accepted", "rule": rule, "origin": new["origin"],
        "old_sha": cur.get("content_sha"), "new_sha": new.get("content_sha"),
    })
    return led


def set_status(led, rule, status, reason):
    if rule not in led["rules"]:
        raise SystemExit("台账里没有 %s" % rule)
    if status not in ("active", "superseded", "retired"):
        raise SystemExit("status 只能是 active / superseded / retired")
    cur = led["rules"][rule]
    if cur["status"] == status:
        print("%s 已是 %s，不重复记录" % (rule, status))
        return led
    led["history"].append({
        "at": datetime.datetime.now().isoformat(timespec="seconds"),
        "rule": rule, "from": cur["status"], "to": status, "reason": reason,
    })
    cur["status"] = status
    cur["status_reason"] = reason
    return led


def _print(led):
    rs = led["rules"]
    act = [r for r in rs.values() if r["status"] == "active"]
    print("规则台账：%d 条（active %d）｜来源 %s（%d 字符，sha1 %s）"
          % (len(rs), len(act), led["source_file"], led["source_len"], led["source_sha1"]))
    due = [r for r in rs.values() if r["review_due"]]
    if due:
        print("  ⚠ 已到复核期 %d 条：%s"
              % (len(due), "、".join("%s(复核日 %s)" % (r["rule"], r["review_after"])
                                     for r in due)))
    else:
        print("  无规则到复核期（复核窗口 %d 天）" % led["review_days"])
    nodate = [r for r in rs.values() if not r["effective_date"]]
    pend = [r for r in rs.values() if r.get("pending_supersede")]
    if pend:
        print("  ⚠ 待接受变更 %d 条（人工规则内容变了，未自动覆盖；用 --accept Rxx 接受，--as-auto 转自动维护）："
              % len(pend))
        for r in pend:
            ps = r["pending_supersede"]
            print("    %s %s → 新标题 %s｜sha %s→%s"
                  % (r["rule"], r["title"][:22], (ps.get("title") or "")[:22],
                     r.get("content_sha"), ps.get("content_sha")))
    if nodate:
        print("  ⚠ 无生效日期 %d 条（无法计算复核期）：%s"
              % (len(nodate), "、".join(r["rule"] for r in nodate)))
    hi = [r for r in rs.values() if r["high_amendment"]]
    if hi:
        print("  高频修订 %d 条（改过 >=2 次，规则本身可能不稳定）：" % len(hi))
        for r in hi:
            print("    %s %s｜修订 %d 次：%s"
                  % (r["rule"], r["title"][:26], r["amendment_count"],
                     "、".join(r["amendment_dates"])))
    ov = led.get("overlaps") or []
    if ov:
        print("  疑似重叠 %d 对（触发条件相似度 >= %.2f，需人工判断是否退役）："
              % (len(ov), OVERLAP_THRESHOLD))
        for p in ov[:10]:
            print("    %s ↔ %s  相似度 %.2f" % (p["a"], p["b"], p["similarity"]))
    non = [r for r in rs.values() if r["status"] != "active"]
    if non:
        print("  非 active %d 条：%s"
              % (len(non), "、".join("%s=%s" % (r["rule"], r["status"]) for r in non)))
    if led.get("history"):
        print("  变更历史 %d 条，最近 3 条：" % len(led["history"]))
        for h in led["history"][-3:]:
            print("    %s %s %s→%s：%s" % (h["at"][:16], h["rule"], h["from"],
                                           h["to"], h["reason"]))


def main():
    ap = argparse.ArgumentParser(description="规则生命周期台账（只读 prompt，只写本地台账）")
    ap.add_argument("--prompt-file", default=DEFAULT_PROMPT)
    ap.add_argument("--review-days", type=int, default=REVIEW_DAYS)
    ap.add_argument("--as-of")
    ap.add_argument("--set-status", action="append", default=[],
                    metavar="R13=retired", help="改状态，可重复")
    ap.add_argument("--accept", action="append", default=[], metavar="R12",
                    help="接受该规则的 pending_supersede，可重复")
    ap.add_argument("--as-auto", action="store_true",
                    help="配合 --accept：把来源改为 auto（以后随 prompt 自动更新）")
    ap.add_argument("--reason", default="")
    ap.add_argument("--write", action="store_true", help="写回 _rules_ledger.json")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    as_of = datetime.date.fromisoformat(a.as_of) if a.as_of else None
    led = build(a.prompt_file, a.review_days, as_of)
    for spec in a.set_status:
        if "=" not in spec:
            raise SystemExit("--set-status 格式应为 R13=retired")
        rule, st = spec.split("=", 1)
        led = set_status(led, rule.strip(), st.strip(), a.reason or "人工指定")
    for rule in a.accept:
        led = accept_supersede(led, rule.strip(), a.as_auto)

    if a.json:
        print(json.dumps(led, ensure_ascii=False, indent=1))
    else:
        _print(led)
    if a.write:
        with open(LEDGER, "w", encoding="utf-8") as f:
            json.dump(led, f, ensure_ascii=False, indent=1)
        print("\n已写入：%s" % LEDGER)


if __name__ == "__main__":
    main()
