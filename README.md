# 模拟炒股多版本对照实验

> 股票模拟交易机器人：10 万元虚拟本金、约 100 只自选股票池，云端 7×24 运行，消息驱动 + LLM 专家团评审，全自动闭环。

## 项目简介

本仓库包含一个 **股票模拟交易系统**，含 **A 股稳健版 / A 股激进版 / 美股版** 三个参数不同的对照实验，以及一个交易工作台。均运行在 WorkBuddy 云端，实现「采集 → 打分 → LLM 评审（交叉验证）→ 交易时段自动成交」的完整闭环。

## 目录结构

| 目录 | 说明 |
|---|---|
| `stock-sim/` | A 股**稳健版**（源码 = 部署目录）|
| `aggressive-app/` | A 股**激进版**（源码 = 部署目录）|
| `us-stock-app/` | **美股版**（源码 = 部署目录，100+ 只美股 + 标普500）|
| `stock-sim-cloud/` | 云服务版（历史留档）|
| `stock-sim-docs/` | 说明书副本（历史留档）|
| `trade-desk/` | 交易工作台（A股/港股/美股/期货实时行情）|
| `deliverables/` | 说明书、复盘、经验库（PLAYBOOK）|

## 快速开始

### 本地运行（纯 Python 标准库，无需安装依赖）

```bash
cd stock-sim && python server.py        # A股稳健版，端口 8000
cd aggressive-app && python server.py   # A股激进版，端口 8000
cd us-stock-app && python server.py     # 美股版，端口 8000
cd trade-desk && python server.py       # 交易工作台，端口 8123
```

访问 `http://localhost:8000/` 或 `http://localhost:8123/` 查看面板。

### 云端部署 / 新设备复现

完整的环境复现（代码 + 云端部署 + 自动化配置）步骤见 **[SETUP.md](./SETUP.md)**。

## 文档

- **[SETUP.md](./SETUP.md)** — 环境复现指南（新设备部署）
- **[HANDOFF.md](./HANDOFF.md)** — 项目交接说明（含参数基线、踩坑口径、已知缺陷台账）
- **[LESSONS.md](./LESSONS.md)** — 经验教训
- `deliverables/stock-sim-manual.html` — 使用说明书（网页版）

## 三版本参数对照

| 参数 | A股稳健版 | A股激进版 | 美股版 |
|---|---|---|---|
| 股票池 | 100 只 A 股 | 100 只 A 股 | 102 只美股 |
| 指数 | 上证 sh000001 | 上证 sh000001 | 标普500 usINX |
| 交易时段 | 9:30-15:00 | 9:30-15:00 | 北京时间 21:30-次日4:00（夏令时）|
| autoTrade（门控）| False | False | False |
| minScore | 2 | 2 | 2 |
| buySigFloor | -6 | -2 | -6 |
| buyPct / maxPosPct | 20% / 30% | 35% / 45% | 20% / 30% |
| minAgree / maxHold | 2 / 8 | 1 / 12 | 2 / 8 |
| 信号源 | 技术+龙虎榜+公告+估值 | 技术+龙虎榜+公告+估值 | 技术+新闻（龙虎榜/公告/估值关闭）|
| 整手 | 100 股 | 100 股 | 1 股 |

> 以上参数以各目录 `server.py` 的 `DEFAULT_CONFIG` 为准；改参数请改代码后同步本表。

## 版本历史

- **v3**（2026-09-25）：评审与执行解耦 + 评审队列 TTL 24h
- **云端全自动版**（2026-10-01）：双版本部署上线 + 唤醒/评审自动化闭环 + Git 版本管理
- **美股版**（2026-10-01）：新增第三版本，A股休市期间美股继续自动跑

## 安全与交易日历

- **写接口鉴权**：设置环境变量 `STOCK_SIM_TOKEN` 后，所有 POST 接口必须携带
  `Authorization: Bearer <token>` 或 `X-Auth-Token: <token>` 请求头；不设置则保持开放。
  上线部署建议务必配置，并让各条自动化在 curl 里带上同样的头。
- **交易日历**：A 股休市日在各 `server.py` 的 `HOLIDAYS` 集合维护，美股休市日在
  `us-stock-app/server.py` 的 `US_HOLIDAYS` 集合维护；每年交易所公布后需补充下一年数据。
