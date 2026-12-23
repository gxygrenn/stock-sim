#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""共享文件写锁（2026-12-23）：本地 WorkBuddy 与老二会写同一批文件，写前拿锁、被占就等，并记录每次写入的起止时间。

用法：
  from _file_lock import locked
  with locked(path, who="_intraday"):        # 默认最多等 180s；超时抛 Busy；持锁超过 stale_s 视为残留锁回收
      ...写文件...
  python _file_lock.py put <tmp> <dst>       # 给非脚本写入用：先写 tmp，再经同一把锁原子替换 dst
  python _file_lock.py log [--tail 20]       # 看最近的写入起止记录
  python _file_lock.py --self-test

锁文件：<path>.lock（JSON：pid/who/ts）；计时日志：脚本目录 _write_timings.jsonl（每次加锁追加 start/end 两行）。
shortcut: 锁按文件路径、非可重入（同一路径别嵌套 locked）；残留锁按 600s 年龄回收，不适合超过 10 分钟的长写。
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(ROOT, "_write_timings.jsonl")


def _ts():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


def _rel(path):
    try:
        return os.path.relpath(os.path.abspath(path), ROOT).replace("\\", "/")
    except Exception:
        return os.path.abspath(path)


def _log(rec):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        pass


class Busy(RuntimeError):
    pass


class locked:
    """文件级互斥锁：O_EXCL 建锁文件；被占则轮询等待；start/end 都记入 _write_timings.jsonl。"""

    def __init__(self, path, wait=180, poll=0.15, stale_s=600, who=None):
        self.path = os.path.abspath(path)
        self.lock = self.path + ".lock"
        self.wait = wait
        self.poll = poll
        self.stale_s = stale_s
        self.who = who or os.path.basename(sys.argv[0] or "?")
        self.waited_ms = 0
        self._t0 = 0.0

    def __enter__(self):
        parent = os.path.dirname(self.lock)
        if parent:
            os.makedirs(parent, exist_ok=True)
        t0 = time.time()
        while True:
            try:
                fd = os.open(self.lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                try:
                    os.write(fd, json.dumps({"pid": os.getpid(), "who": self.who,
                                             "ts": _ts()}, ensure_ascii=False).encode("utf-8"))
                finally:
                    os.close(fd)
                self.waited_ms = int((time.time() - t0) * 1000)
                self._t0 = t0
                _log({"ev": "start", "file": _rel(self.path), "who": self.who,
                      "pid": os.getpid(), "ts": _ts(), "waited_ms": self.waited_ms})
                return self
            except FileExistsError:
                try:
                    if time.time() - os.path.getmtime(self.lock) > self.stale_s:
                        os.remove(self.lock)   # 进程异常退出残留的锁：按年龄回收
                        continue
                except OSError:
                    pass
                if time.time() - t0 > self.wait:
                    raise Busy("等锁超时 %ss：%s" % (self.wait, _rel(self.path)))
                time.sleep(self.poll)

    def __exit__(self, exc_type, exc, tb):
        try:
            os.remove(self.lock)
        except OSError:
            pass
        _log({"ev": "end", "file": _rel(self.path), "who": self.who, "pid": os.getpid(),
              "ts": _ts(), "waited_ms": self.waited_ms,
              "held_ms": int((time.time() - self._t0) * 1000),
              "err": exc_type.__name__ if exc_type else None})
        return False


def put(tmp, dst, wait=180):
    """把已写好的临时文件在锁内原子替换到目标路径。"""
    with locked(dst, wait=wait, who="put"):
        os.replace(tmp, dst)


def _cmd_log(tail):
    try:
        lines = open(LOG, encoding="utf-8").read().splitlines()
    except OSError:
        return 0
    for ln in lines[-tail:]:
        try:
            r = json.loads(ln)
        except Exception:
            continue
        if r.get("ev") == "start":
            print("%s start %-42s %-14s waited=%sms" % (r.get("ts"), r.get("file"), r.get("who"), r.get("waited_ms")))
        else:
            print("%s end   %-42s %-14s held=%sms err=%s" % (r.get("ts"), r.get("file"), r.get("who"),
                                                             r.get("held_ms"), r.get("err")))
    return 0


def _self_test():
    import tempfile
    import threading
    global LOG
    d = tempfile.mkdtemp(prefix="wlock_")
    old_log, LOG = LOG, os.path.join(d, "timings.jsonl")
    target = os.path.join(d, "shared.json")
    order = []
    try:
        def holder():
            with locked(target, who="A"):
                order.append("A-start")
                time.sleep(0.35)
                order.append("A-end")

        t = threading.Thread(target=holder)
        t.start()
        time.sleep(0.05)
        with locked(target, who="B", wait=5, poll=0.02) as lk:
            order.append("B-start")
        t.join()
        assert order == ["A-start", "A-end", "B-start"], order
        assert lk.waited_ms >= 200, lk.waited_ms
        assert not os.path.exists(target + ".lock")
        rows = [json.loads(x) for x in open(LOG, encoding="utf-8") if x.strip()]
        assert [r["ev"] for r in rows] == ["start", "end", "start", "end"], rows
        assert rows[2]["waited_ms"] >= 200 and rows[1]["who"] == "A"
        # put：临时文件原子替换
        tmp = os.path.join(d, "x.tmp")
        open(tmp, "w", encoding="utf-8").write("ok")
        put(tmp, target)
        assert open(target, encoding="utf-8").read() == "ok" and not os.path.exists(tmp)
        # 残留锁：老于 stale_s 会被回收
        open(target + ".lock", "w").write("stale")
        os.utime(target + ".lock", (time.time() - 999, time.time() - 999))
        with locked(target, wait=1):
            pass
        print("self-test ok")
        return 0
    finally:
        LOG = old_log


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", choices=["put", "log"])
    ap.add_argument("args", nargs="*")
    ap.add_argument("--tail", type=int, default=20)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return _self_test()
    if a.cmd == "put" and len(a.args) == 2:
        put(a.args[0], a.args[1])
        print("put ok -> %s" % a.args[1])
        return 0
    if a.cmd == "log":
        return _cmd_log(a.tail)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
