import json, sys
sys.path.insert(0, '.')
import _self_check as sc

DATE = "2026-12-28"
items = [
  {
    "account": "us",
    "date": DATE,
    "summary": "美股今日日间未开盘（12-25 圣诞休市，12-25 净值行 86064.49 与当前总资产逐分相等），当日盈亏约 0 元（复算：86064.49 减 86064.49；事实包「约 +678.36」系持仓 preClose 停在 12-23 的跨场价差，非本场新增）。6 只持仓累计 6 只浮盈；现金占比 16.7%，威瑞森权重 20.02% 微越 20% 线。6 条待评审约 0.6h 后触及 24h 时限，早于今晚 22:30 后的评审窗口。",
    "bullets": [
      "成交：按北京日期 0 笔；12-25 00:23 买 IBM@284.94 与亚马逊@274.07，两批较现价 -0.14% 与 +0.05%。",
      "持仓：报价列 5 只上涨 1 只下跌（仍停在 12-24 场涨幅）；累计 6 只浮盈，博通浮盈 3.99% 居前、亚马逊 0.05% 垫底。",
      "集中度：威瑞森占 20.0% 贴近 20% 上限线，博通占 17.1%，前二合计 37.2%；行业电信 20%、半导体 17%。",
      "现金与队列：现金占比 16.7%（14336 元）无满仓风险，6/8 席空 2 席；6 条待评审已等 23.4h、约 0.6h 后到期。",
      "窗口错配：6 条候选（Meta、GE 等）预计 17:53 触达 24h 时限，早于 22:20 后评审窗约 4.5h；威瑞森初审已因 20% 上限被否。"
    ],
    "lessons": [
      "入队时限与评审窗错配再复现：6 条候选按 24h 时限将于 17:53 失效，早于 22:20 后评审窗约 4.5h，14336 元备用金无法在该窗前配置。建议把评审 TTL 起算点改为下一评审窗口开启时刻（服务端逻辑，待人工确认）。"
    ],
    "score": 0
  },
  {
    "account": "cn_conservative",
    "date": DATE,
    "summary": "今日约 -237.02 元（服务端 todayPnl，-0.26%），上证 -0.11%，跑输约 0.15pp。成交 0 笔：14:38 泸州老窖 BUY 获批（评审价 91.06）后同秒因 70% 防守档剩余额度 1414 元低于最小下单 2000 元被驳回，该股收盘 90.84（较评审价 -0.24%）。现金占比 31.9% 在防守档内合理，但批准单空转暴露评审预算与执行裁剪口径不一。",
    "bullets": [
      "成交与驳回：今日成交 0 笔；泸州老窖 BUY 91.06 获批，执行端按 70% 档算剩 1414 元低于 2000 元最低额驳回。",
      "持仓表现：7 只持仓中 2 只上涨、5 只下跌；3 只浮盈、3 只浮亏，公牛 1 只约平成本。海大 -1.54% 最弱，公牛 +1.95% 最强。",
      "仓位结构：现金占比 31.9%（29500 元）对应仓位 68.1%，低于 70% 防守线；恒生占 16.5%、美的占 11.1%，家电 22%。",
      "信号与记录：今日 reviewLog 36 条记录（35 HOLD / 1 BUY），去重 21 只；R45 标 18 次、R24 标 15 次为主拦截。",
      "待执行队列：approved 与 waiting 均为 0，无临近保质期批单；今晨 4 条旧候选等 32.4h 超 24h 时限作废。"
    ],
    "lessons": [
      "R21 预算与执行裁剪不一：note 按 5900 元预算判泸州老窖可放行，执行端按 70% 档只剩 1414 元低于 2000 元起买额而驳回（收低 0.24%，避亏约 14 元）。建议预检按执行端公式算可买额，不足不送 BUY。"
    ],
    "score": 0
  },
  {
    "account": "cn_aggressive",
    "date": DATE,
    "summary": "今日约 -332.52 元（服务端 todayPnl），跑输上证（-0.11%）约 0.27pp。唯一成交为 13:55 加仓恒生电子 448 股@24.94（11173 元），成交后 +0.12% 仅来自买价低于评审价 24.97 共 0.03 元，评审后股价未涨。泸州老窖今日 -2.48% 单票拖累约 430 元，超过账户亏损总额。现金占比 23.9%，仓位 76.1% 在 80% 档内。",
    "bullets": [
      "成交复盘：13:55 加仓恒生电子 448 股@24.94，买后 +0.12%（收盘价与评审价同为 24.97）；量比 0.77 缩量。",
      "持仓结构：7 只持仓中 2 只上涨、5 只下跌，2 只浮盈、5 只浮亏。海控收盘 +2.84% 最强，海天收盘 -1.11% 且累计 -5.68%。",
      "集中度：老窖权重 19.4% 贴近 20% 线、恒生权重 17.5%，前二合计 36.9%；白酒 19%、金融科技 17%，汾酒因此受限。",
      "信号与记录：今日 reviewLog 35 条记录（34 HOLD / 1 BUY），去重 15 只；R45 标 30 次、R24 标 19 次。",
      "待执行队列：6 条 waiting（老窖、汾酒等）14:55 入队、剩约 21.7h，可撑过明日早盘窗；老窖已占 19.4%，加仓受 20% 线约束。"
    ],
    "lessons": [
      "缩量贴线放行：恒生电子加仓时量比 0.77、20 日涨幅 24.8% 距 25% 线仅 0.2%，仍放行 11173 元，评审后股价未动。建议 note 对贴线且量比低于 0.8 者先核验承接再送 BUY（观察项）。"
    ],
    "score": 0
  }
]

fake_states = {}
for it in items:
    acc = it['account']
    s = json.load(open(f'snap/2026-12-28/state_{acc}.json', encoding='utf-8'))
    s['dailyReviews'] = [it]
    fake_states[acc] = s
    print(f"{acc}: summary={len(it['summary'])} bullets={[len(b) for b in it['bullets']]} lessons={[len(l) for l in it['lessons']]}")

ok = True
for acc, label, tag in sc.ACCOUNTS:
    f = json.load(open(f'snap/2026-12-28/facts_{acc}.json', encoding='utf-8'))
    st = fake_states[acc]
    tr = sc.build_truth(acc, f, st, DATE)
    rv = [it for it in items if it['account'] == acc][0]
    res = []
    sc.check(tr, rv, DATE, res)
    nf = sum(1 for r in res if r['level'] == 'FAIL')
    nw = sum(1 for r in res if r['level'] == 'WARN')
    print(f"CHECK {acc}: FAIL={nf} WARN={nw}")
    for r in res:
        print('  ', r['level'], r['code'], r['msg'])
    if nf or nw:
        ok = False

if ok:
    json.dump(items, open('_reviews.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    json.dump(items, open('_reviews_daily_1228.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    print("saved _reviews.json and _reviews_daily_1228.json")
else:
    print("NOT SAVED due to warnings/fails")
    sys.exit(1)
