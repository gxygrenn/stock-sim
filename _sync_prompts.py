"""校验（可加 --fix 修复）两个 WorkBuddy 库里共享任务的提示词入口桩。

约定：所有可变指令只写在仓库根目录的共享文件里（_intraday_entry.md / _intraday_prompt.md /
_review_prompt.md / _premarket_prompt.md / _intraday_gate.py 等），自动化 prompt 只是一行指向文件的桩。
这样国内版(:50) 与国际版(:20) 任一方改文件，另一方下一轮立即生效；若客户端的缓存把 DB prompt 写回旧内容，
跑 `python _sync_prompts.py --fix` 即可把两边重新对齐。
"""
import os
import sqlite3
import sys
import time

ROOT = 'C:/Users/49928/WorkBuddy/2026-09-30-19-04-40'
DBS = [
    'C:/Users/49928/.workbuddy/workbuddy.db',
    'C:/Users/49928/.workbuddy-ai/workbuddy.db',
]
TASKS = [
    ('deb162ad', '_intraday_entry.md'),
    ('15239673', '_intraday_entry.md'),
    ('542678ed', '_review_prompt.md'),
    ('2dbed611', '_review_prompt.md'),
    ('c45c4892', '_premarket_prompt.md'),
    ('03a0f6cd', '_premarket_prompt.md'),
]


def stub(fname):
    return '先用 Read 读取 ' + ROOT + '\\' + fname + ' 全文，并严格按该文件执行。'


def main():
    fix = '--fix' in sys.argv
    bad = 0
    for db in DBS:
        if not os.path.exists(db):
            print('MISSING DB', db)
            bad += 1
            continue
        con = sqlite3.connect(db, timeout=15)
        for prefix, fname in TASKS:
            row = con.execute(
                "select id, prompt from automations where id like ? and deleted_at is null",
                (prefix + '%',),
            ).fetchone()
            if not row:
                continue
            exp = stub(fname)
            ok = row[1] == exp
            if not ok:
                bad += 1
                print('DRIFT', prefix, os.path.basename(db), 'len', len(row[1] or ''))
                if fix:
                    con.execute(
                        "update automations set prompt=?, updated_at=? where id=?",
                        (exp, int(time.time() * 1000), row[0]),
                    )
            else:
                print('ok   ', prefix, fname)
        if fix:
            con.commit()
        con.close()
    if bad and not fix:
        print('FAIL: %d drifted (run with --fix)' % bad)
        return 1
    print('done, drifted=%d fix=%s' % (bad, fix))
    return 0


if __name__ == '__main__':
    sys.exit(main())
