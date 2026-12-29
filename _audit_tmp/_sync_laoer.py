import sqlite3, time, hashlib

ROOT = 'C:/Users/49928/WorkBuddy/2026-09-30-19-04-40'
pairs = [
    ('15239673', '_intraday_entry.md'),
    ('2dbed611', '_review_prompt.md'),
    ('03a0f6cd', '_premarket_prompt.md'),
]
DB = 'C:/Users/49928/.workbuddy-ai/workbuddy.db'
con = sqlite3.connect(DB, timeout=15)
for prefix, fname in pairs:
    stub = '先用 Read 读取 ' + ROOT + '\\' + fname + ' 全文，并严格按该文件执行。'
    cur = con.execute(
        "update automations set prompt=?, updated_at=? where id like ? and deleted_at is null",
        (stub, int(time.time() * 1000), prefix + '%'),
    )
    print(prefix, 'rows', cur.rowcount, 'stub', stub)
con.commit()
for prefix in ('15239673', '2dbed611', '03a0f6cd'):
    r = con.execute("select id,name,status,rrule,next_run_at,length(prompt),substr(prompt,1,80) from automations where id like ?", (prefix + '%',)).fetchone()
    print(r)
con.close()
