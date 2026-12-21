# FinGraghAgent

**从财报证据到五日预测。** 面向人工智能产业链的股票研究 Agent。你可以问「寒武纪未来五个交易日怎么看？」也可以问「哪些公司真在做光模块，依据是什么？」Agent 先按研究日查当时已披露的资料，再调用量化工具比较预测和基线。业务判断可以点回财报原页。

![FinGraghAgent 网页封面：从财报证据到五日预测](docs/assets/cover.png)

[快速启动](#在-windows-打开网页) · [三分钟上手](#三分钟上手) · [看输出样例](docs/output-examples.md) · [独立 MCP](docs/industry-mcp.md) · [工作原理](#工作原理) · [实验结果](#实验结果) · [项目模块](#项目模块) · [界面实拍](#界面实拍)

不安装也可以直接看首页全貌：[桌面整页](docs/assets/showcase-full.webp?raw=1) · [手机整页](docs/assets/showcase-mobile.webp?raw=1)。

## 在 Windows 打开网页

**FinGraghAgent 是一个用财报证据做股票研究的助手。** 在[研究对话](http://127.0.0.1:8000/chat)选一个研究日，用自然语言问同行、走势或历史策略。它查图谱、核对原文，再按问题计算并画图。[案例工作台](http://127.0.0.1:8000/#agent)可以离线查看归档数据，离线查询不代表 Agent 的回答。

[下载主分支 ZIP](https://github.com/6Youngior/knowledgeGraph/archive/refs/heads/main.zip) 并解压。主分支已包含研究对话、按需预测和回测；想试最新的对话界面改动，可以下载 [dot 开发版 ZIP](https://github.com/6Youngior/knowledgeGraph/archive/refs/heads/dot/fingragh-course-polish.zip)。在解压后的仓库根目录打开终端，按需要选择启动方式。

### 只看本地归档

需要 **Python 3.11+**。首次运行会联网安装 Python 依赖，不用装 Node.js，也不用 API 密钥。

- Windows：`.\start.cmd`
- macOS / Linux：`python3 code/launch.py`

按终端给出的地址打开[研究对话](http://127.0.0.1:8000/chat)，可以先写问题；本模式不调用模型，发送需要先开启模型。无需模型即可打开[案例工作台](http://127.0.0.1:8000/#agent)，查看图谱、财报页码和预测回放。Windows 入口不需要调整 PowerShell 执行策略。

### 启动 Agent 对话

另需 **Node.js 22.19+**。先把 `.env.example` 复制为 `.env`（已有则编辑，不要覆盖），填入自己的 `LLM_BASE_URL`、`LLM_MODEL` 和 `LLM_API_KEY`。通用兼容接口使用 `LLM_PROVIDER=openai-compatible`。不要提交 `.env`。

- Windows：`.\start.cmd chat`
- macOS / Linux：`python3 code/launch.py chat`

首次运行会安装对话和知识图谱依赖，启动时不会调用模型。仓库随附早期 299 份财报逐页文本与 4 份精选公告的全文索引，不需要另下复现包即可使用对应工具。扩展图谱的其他原文仍通过证据附带的来源链接查看。打开[研究对话](http://127.0.0.1:8000/chat)后，发送消息才会使用模型服务，可能产生费用。切换研究日会开启新对话，不继承终端历史。

如端口被占用，追加 `--port 8017`；只安装并检查、不启动时，追加 `--check`。按 **Ctrl+C** 停止服务。

**查今天的公开消息（可选）：** 按[安装说明](code/agent/README.md)配置本机 Open WebSearch 后，研究对话会出现「查最新」。只有确认关键词才会发给 Bing，返回的是待核验的公开线索；不会进入历史研究对话或用于历史预测。

其他入口：[项目首页](http://127.0.0.1:8000/)查看实验对照和历史案例，[市场监控](http://127.0.0.1:8000/watchlist)查看产业链、板块轮动和资金流。

## 三分钟上手

**在研究对话里试一次追问。** 把研究日设为 2026 年 12 月 11 日，问「查中际旭创的光模块同行。用新易盛和光迅科技作参照，按该日收盘重算未来五个交易日，和仅收盘价基线一起画图。」再问「只保留新易盛，重新算一次。」你能看到被引用的原文、实际用到的同行和这次计算的预测曲线。

**在案例工作台里核对归档。** 下面是另一个研究日（2026 年 10 月 12 日）的历史案例，无需模型即可查看；它和上面按需计算不是同一版模型。

<picture>
  <source media="(max-width: 640px)" srcset="docs/assets/workspace-mobile.png">
  <img src="docs/assets/workspace-paper.png" alt="案例工作台：寒武纪与海光信息的五日预测、业务引文与财报页码">
</picture>

1. **先看预测。** 离线启动后，在工作台选择「AI 加速芯片，五日预测谁排前三？」。点「本地对比前两家五日曲线」，对照「量价＋图谱」与「仅量价」。
2. **再看依据。** 点开同行证据，核对是谁、做什么、何时披露，以及财报第几页。把研究日移到披露之前，可以看到后来披露的证据不再出现。财报外链需要联网。
3. **最后看交易账单。** 在[浪潮信息复盘](http://127.0.0.1:8000/#profit-case)里，先看五日预测，再揭晓走势和扣费账单。页面同时保留亏损反例。

## 使用研究对话

启动本地服务后，在浏览器打开 `/chat`。配置模型后可以发送问题和继续追问。回答中的图表可以直接查看，点「查看研究底稿」可核对工具结果、数据口径及财报出处。[打开研究对话](http://127.0.0.1:8000/chat)

- **选模型和时间。** 输入框下方可切换模型和「研究日 / 最新归档」。研究日只看所选日期及以前已披露的资料；最新归档使用本地最近可用日期，不是实时行情，也不会自动搜索。切换模型或日期会开始新对话，原记录仍可查看。额外模型可在 `.env` 的 `FINGRAPH_WEB_MODELS` 中配置，使用同一服务地址与密钥。
- **找已有预测的日期。** 「预测日期」列出已有五日预测归档的研究日，适合复核历史结果。
- **找回会话和草稿。** 打开「历史会话」，可按标题、公司、证券代码或研究日搜索，也可改名或删除。列表显示会话发起时间、研究日和已完成轮次。当前浏览器最多保留 12 个会话，输入草稿随会话或研究日保存，可在同一标签页刷新后找回。
- **恢复后继续提问。** 在同一页面恢复仍有效的模型会话时，可以接着追问。刷新页面后仍可查看已保存的问答和底稿，再次发送会开启新的模型会话，请在问题中写明研究对象。
- **导出研究报告。** 在「历史会话」中选一条会话，点「生成报告」预览关键发现、逐轮回答摘录和证据出处，再点「下载 PDF」直接保存文件。单轮回答也可以用「复制研究摘要」导出 Markdown。

## 工作原理

**同一个行业标签，不代表做同一门生意。** 例如，销售整机光模块、供货器件和做激光芯片，是产业链上的不同角色。FinGraghAgent 用财报把关系记成「公司 → 产品或业务 → 行业角色」，同时保留**披露时间、原文引句和页码**。

```text
自然语言问题 + 研究日
  → Agent 选择工具
  → 时序图谱只查当日已披露的关系 → 同行候选 + 财报页
  → 量化工具对照启用与不启用同行信息的五日估算
  → 历史回放单独揭晓实际行情 → 核对预测与扣费模拟
```

Agent 负责选工具、解释结果，预测值由量化模型计算。**案例工作台的归档预测**用 Qlib Alpha158 与 LightGBM，在原有 38 只 A 股中对照「仅量价」和「量价＋图谱」。**研究对话的按需预测**用冻结的收盘价岭回归模型，对照「仅收盘价」和「收盘价＋图谱」，并可在有足够行情和同行证据的扩展池重算。两套结果不能混用。[查看样本覆盖](docs/final/INDUSTRY_COVERAGE.md) · [按需模型复核](docs/live-quant-audit.md)

<picture>
  <source media="(max-width: 640px)" srcset="docs/assets/ai-atlas-mobile.webp">
  <img src="docs/assets/ai-atlas.webp" alt="产业图谱：DeepSeek-R1 发布与百度千帆上架是两条不同的记录">
</picture>

## 实验结果

完整评测：[Markdown](docs/evaluation/README.md) · [原始交互 HTML](docs/evaluation/research-evaluation.html)。

| 要回答的问题 | 实测结果 | 结论边界 |
| --- | --- | --- |
| **比文本检索少翻多少页？** | 双方都答对的 7 道同业题，图谱流程核查 **65 页**，BM25 流程 **118 页**。 | 首轮全部 9 题分别答对 **7/9 和 8/9**。页数是整条流程的结果，不等于图谱单独贡献或 API 省费。 |
| **历史上有没有算得准、扣费后赚钱的案例？** | 浪潮信息 2026-04-07：图谱组预测五日 **+2.27%**，实际 **+14.34%**；按归档价格模拟一笔，扣费后 **+517.94 元（+8.26%）**。 | 这是事后选例，两种模型都看对方向、都低估幅度。不能推断未来收益，也不能归因于图谱；同股另有亏损反例。 |

<picture>
  <source media="(max-width: 640px)" srcset="docs/assets/profit-demo-mobile.webp">
  <img src="docs/assets/profit-demo.webp" alt="历史账单：浪潮信息的盈利与亏损案例，以及全部八笔模拟交易">
</picture>

<details>
<summary>展开 RAG 对照截图与实验原始记录</summary>

<picture>
  <source media="(max-width: 640px)" srcset="docs/assets/f02-proof-mobile.webp">
  <img src="docs/assets/f02-proof.webp" alt="光模块同业题：三家入选公司的九页依据与另外两家未入选的原因">
</picture>

- **光模块案例：** 图谱流程核验 9 页，旧 BM25 记录 34 页。固定三家同行和业务引文再对照，预建表核验 9 页，临时读表核验 12 页。[逐页复核](data/final_benchmark/F02_REPLAY.md) · [9 题明细](data/final_benchmark/PEER_FINANCIAL.md)
- **生成式 RAG：** 另一组 12 题，冻结的 BM25+LLM 答卷 10/12；图谱首轮 8/12；对旧答卷补图谱线索并重算后 11/12。不是独立重跑模型。[复核记录](data/final_benchmark/RAG_PAIR.md)
- **盈利与亏损：** [单股账单与反例](data/final_forecast/PROFIT_CASE.md) · [跨期结果和量价基线](data/final_forecast/) · [换仓与费用压力测试](data/final_forecast/SIGNAL_STRESS.md) · [延伸回测账本](data/shadow_trial/ACCOUNT_LEDGER.md)。2025 年旧模拟图谱组未跑赢量价；延伸检验五条路径有三条胜过仅收盘价模型，且共享同一段行情。

</details>

## 项目模块

### 知识图谱与 GraphMCP

按公司、产品和业务关系检索，按研究日过滤披露，并回查原始公告和财报页。同一个 GraphMCP 可通过 stdio 独立接入客户端，不用先开网页或配置模型；也可以直接运行本地样例，查看日期前后两次查询的返回差别。研究对话可调用产业链、板块关联与轮动、事件追踪；市场监控另有更完整的自选、资金切片和板块视图。

[产业证据 MCP](docs/industry-mcp.md) · [GraphMCP 接口](docs/GraphMCP.md) · [市场监控](docs/MarketWatch.md) · [数据来源与覆盖](docs/market-branch/README.md)

### Agent 与研究工作台

FinGraghAgent 根据问题选择图谱或量化工具，再解释工具结果。需要图表时，Agent 可以把工具数据画在回答里；需要印证业务事实时，可以引用对应的财报原页。离线工作台按选定的案例或参数读取本地数据，可以独立复核预测和披露时间。[近期走势数据口径](docs/agent-market-history.md)

在已配置模型的研究对话中，可以先根据研究日已披露的财报找可比公司，再把这组同行交给量化工具，**按本次参数计算**五日路径，对比仅收盘价和收盘价＋同行。计算使用本地行情和独立冻结模型，不复用旧的预测档案，也不是联网实时报价。换一组同行可以重算；没有足够行情或双方证据时会说明缺口。还可以针对指定业务或股票池实际跑扣费回测，对照仅收盘价与同池等权。历史模拟不是实盘。[验收问题与两组回测](docs/agent-acceptance.md) · [预测模型复核](docs/live-quant-audit.md)

留出期的历史复核没有发现这个按需模型胜过简单的收盘价或零涨跌基线。换同行会改变估算，但不等于预测更准。

开发架构：对话引擎 Pi、知识图谱 MCP 和量化工具共用同一个研究日期约束。

[独立对话界面](site/chat.html) · [对话消息与展示](site/agent-chat.js) · [Pi 会话服务](code/pi_chat.py) · [知识图谱 MCP 实现](code/mcp_server.py) · [服务入口](code/app.py) · [可选 Pi 终端](code/agent/)

### 对比实验与评测

查看同业问答、Codex 直接查档、RAG 对照及历史模拟的原始记录。检索评测看答案和出处，量化评测看预测、基线和扣费结果。

[问答与证据](data/final_benchmark/ANSWER_PROOF.md) · [RAG 对照](data/final_benchmark/RAG_PAIR.md) · [量化结果与基线](data/final_forecast/)

## 演示与复现

[Agent 验收与 RAG 对照口径](docs/agent-acceptance.md) · [五分钟演示与离线备选路线](docs/final/WEB_DEMO.md) · [技术报告、Poster 与复现材料](docs/final/) · [来源与授权](ATTRIBUTIONS.md)

## 界面实拍

以下截图均为离线页面，不含模型对话。首页长图从导航栏一直到页脚，保留初次打开时的折叠状态。想看财报引文或逐笔账单，可以直接打开对应的展开图。

| 页面或内容 | 桌面 · 1440 px | 手机 · 390 px |
| --- | --- | --- |
| 项目首页 | [整页](docs/assets/showcase-full.webp?raw=1) | [整页](docs/assets/showcase-mobile.webp?raw=1) |
| 案例工作台 | [查看原图](docs/assets/workspace-paper.png?raw=1) | [查看原图](docs/assets/workspace-mobile.png?raw=1) |
| 产业图谱 · 产品发布与上架 | [查看原图](docs/assets/ai-atlas.webp?raw=1) | [查看原图](docs/assets/ai-atlas-mobile.webp?raw=1) |
| 交易复盘 · 全部八笔账单 | [查看原图](docs/assets/profit-demo.webp?raw=1) | [查看原图](docs/assets/profit-demo-mobile.webp?raw=1) |
| 光模块同业题 · 财报页码 | [查看原图](docs/assets/f02-proof.webp?raw=1) | [查看原图](docs/assets/f02-proof-mobile.webp?raw=1) |

[用本地网页重新截取这些界面](code/capture_readme.py)
