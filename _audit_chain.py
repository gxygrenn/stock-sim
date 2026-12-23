# -*- coding: utf-8 -*-
"""追加式哈希链（2026-12-20，借鉴 Vibe-Trading governance/ledger.py）。

给 `_review_submitted.jsonl`、`_param_changes.log` 这类「事后归因要靠它」的审计日志
加上防篡改：每条记录附 `_chain = {seq, ts, kind, prev, hash}`，
hash = sha256(prev + "\n" + sort-keys 规范 JSON(原记录) + "\n" + seq + "|" + ts + "|" + kind)。
`verify()` 逐行重算，任何一行被改/删/插都会在第一个坏行停下；
`append_line()` 在链已损坏时**拒绝继续追加**（抛 ChainError），而不是往坏链上续写。

兼容：允许文件头部存在旧格式（无 `_chain`）行，链从第一条带 `_chain` 的行开始；
新文件从 GENESIS 起链。

用法:
  python _audit_chain.py verify <path>      # 退出码 0=完整，1=损坏
"""
import _file_lock
import datetime
import hashlib
import json
import os
import sys

GENESIS = "0" * 64


class ChainError(RuntimeError):
    pass


def canon(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _hash(prev, seq, ts, kind, body):
    raw = "%s\n%s\n%s|%s|%s" % (prev, canon(body), seq, ts, kind)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def read_rows(path):
    rows = []
    if not os.path.exists(path):
        return rows
    with open(path, encoding="utf-8") as fp:
        for line in fp:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except Exception:
                rows.append({"_unparsable": line[:80]})
    return rows


def verify_rows(rows):
    """返回 (ok, checked, bad_index, reason)。只检查第一条带 _chain 的行之后的部分。"""
    prev = GENESIS
    last_seq = 0
    checked = 0
    started = False
    for i, r in enumerate(rows):
        ch = r.get("_chain") if isinstance(r, dict) else None
        if ch is None:
            if started:
                return False, checked, i, "链开始后出现无 _chain 的行"
            continue
        started = True
        checked += 1
        if ch.get("prev") != prev:
            return False, checked, i, "prev 断裂"
        if ch.get("seq") != last_seq + 1:
            return False, checked, i, "seq 不连续（期望 %d）" % (last_seq + 1)
        body = {k: v for k, v in r.items() if k != "_chain"}
        if _hash(prev, ch.get("seq"), ch.get("ts"), ch.get("kind"), body) != ch.get("hash"):
            return False, checked, i, "hash 不符（记录被改）"
        prev = ch["hash"]
        last_seq = ch["seq"]
    return True, checked, -1, ""


def verify(path):
    return verify_rows(read_rows(path))


def append_line(path, kind, rec):
    """给 rec 挂上 _chain 后追加一行。链损坏 / 上次写入未以换行结尾时抛 ChainError。
    整段读取-校验-追加在文件锁里，另一方正在写就等它写完（_write_timings.jsonl 记起止时间）。"""
    with _file_lock.locked(path, wait=120, who="audit_chain"):
        rows = read_rows(path)
        ok, checked, bad, reason = verify_rows(rows)
        if not ok:
            raise ChainError("哈希链已损坏（%s 第 %d 行：%s），拒绝继续追加" % (os.path.basename(path), bad, reason))
        prev, seq = GENESIS, 0
        for r in reversed(rows):
            ch = r.get("_chain") if isinstance(r, dict) else None
            if ch:
                prev, seq = ch["hash"], ch["seq"]
                break
        ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        body = dict(rec)
        body.pop("_chain", None)
        ch = {"seq": seq + 1, "ts": ts, "kind": kind, "prev": prev,
              "hash": _hash(prev, seq + 1, ts, kind, body)}
        out = dict(body)
        out["_chain"] = ch
        need_nl = False
        if os.path.exists(path) and os.path.getsize(path) > 0:
            with open(path, "rb") as fp:
                fp.seek(-1, os.SEEK_END)
                need_nl = fp.read(1) != b"\n"
        with open(path, "a", encoding="utf-8") as fp:
            if need_nl:
                fp.write("\n")
            fp.write(json.dumps(out, ensure_ascii=False) + "\n")
        return out


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "verify":
        ok, n, bad, reason = verify(sys.argv[2])
        print("%s：%s（检查 %d 条）%s" % (
            sys.argv[2], "完整" if ok else "损坏", n,
            "" if ok else "｜首个坏行 #%d：%s" % (bad, reason)))
        return 0 if ok else 1
    print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
