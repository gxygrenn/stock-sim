import sqlite3, os, datetime

ROOT = 'C:/Users/49928/WorkBuddy/2026-09-30-19-04-40'
m = sqlite3.connect('file:C:/Users/49928/.workbuddy/workbuddy.db?mode=ro', uri=True)
l = sqlite3.connect('file:C:/Users/49928/.workbuddy-ai/workbuddy.db?mode=ro', uri=True)


def get(con, pat):
    return con.execute(
        "select prompt from automations where id like ? and deleted_at is null", (pat + '%',)
    ).fetchone()[0]


# 1) entry prompt (identical both sides)
entry = get(m, 'deb162ad')
assert entry == get(l, '15239673')
open(ROOT + '/_intraday_entry.md', 'w', encoding='utf-8', newline='\n').write(entry.rstrip() + '\n')

# 2) premarket prompt = laoer's newer version (has daily_commit pre-step)
pre = get(l, '03a0f6cd')
open(ROOT + '/_premarket_prompt.md', 'w', encoding='utf-8', newline='\n').write(pre.rstrip() + '\n')

# 3) review prompt = laoer's newer version + file-target fixes
rev = get(l, '2dbed611')
reps = [
 ("2. 落地方式：用 automation_update（mode=update，id=15239673-86d3-4a20-8fb6-d57bfd611e14）更新「盘中引擎」的 prompt —— 先 view 读出现有全文，**只在【裁决核心原则】段内新增或替换对应 R 条目**（沿用 R1/R2/R3…编号，新条续号），其余文字逐字保留，不得重写、删减其他段落。",
  "2. 落地方式：直接编辑共用规则文件 `C:/Users/49928/WorkBuddy/2026-09-30-19-04-40/_intraday_prompt.md`（国内版 :50 与国际版 :20 两个盘中任务都读这一份；两个盘中任务的自动化 prompt 只是指向 `_intraday_entry.md` 的入口桩，**不要改自动化 prompt**）—— 先 Read 读出现有全文，**只在【裁决核心原则】段内新增或替换对应 R 条目**（沿用 R1/R2/R3…编号，新条续号），其余文字逐字保留，不得重写、删减其他段落。"),
 ("4. 更新后必须再 view 一次核对：", "4. 更新后必须再 Read 一次核对："),
 ("当天已生效的条目，在报告末写明改的是哪个自动化、哪一条。", "当天已生效的条目，在报告末写明改的是 `_intraday_prompt.md`、哪一条 R。"),
 ("5. 同步规则文本：主引擎 prompt 里写死旧数值的 R 条目（如 R10/R11 的 takeProfitPct 与临界区、R36 的参数说明、R21 的仓位档位）用 automation_update 只改那几处数字，其余逐字保留，并 view 核对。",
  "5. 同步规则文本：`_intraday_prompt.md`（两个盘中任务共用的规则文件）里写死旧数值的 R 条目（如 R10/R11 的 takeProfitPct 与临界区、R36 的参数说明、R21 的仓位档位）用 Edit 只改那几处数字，其余逐字保留，并 Read 核对。"),
 ("按第三部分把评审标准类修正写进「盘中引擎」prompt；", "按第三部分把评审标准类修正写进 `_intraday_prompt.md`；"),
]
for a, b in reps:
    n = rev.count(a)
    print('hit', n, a[:26])
    assert n == 1, a[:50]
    rev = rev.replace(a, b)
for bad in ('automation_update', 'view 一次', '「盘中引擎」prompt'):
    print('residual', repr(bad), rev.count(bad))
open(ROOT + '/_review_prompt.md', 'w', encoding='utf-8', newline='\n').write(rev.rstrip() + '\n')

# 4) backup laoer DB before writing
bkdir = ROOT + '/backup/laoer-db-' + datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
os.makedirs(bkdir, exist_ok=True)
dst = sqlite3.connect(bkdir + '/workbuddy.db')
l.backup(dst)
dst.close()
print('backup ->', bkdir, os.path.getsize(bkdir + '/workbuddy.db'))
for f in ('_intraday_entry.md', '_review_prompt.md', '_premarket_prompt.md'):
    print(f, os.path.getsize(ROOT + '/' + f))
