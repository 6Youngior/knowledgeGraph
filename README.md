# FinGraghAgent

**从财报证据到五日预测。** 面向人工智能产业链的股票研究 Agent。你可以问「寒武纪未来五个交易日怎么看？」也可以问「哪些公司真在做光模块，依据是什么？」Agent 先按研究日查当时已披露的资料，再调用量化工具比较预测和基线。业务判断可以点回财报原页。

![FinGraghAgent 网页封面：从财报证据到五日预测](docs/assets/cover.png)

[Windows 快速启动](#在-windows-打开网页) · [三分钟上手](#三分钟上手) · [看输出样例](docs/output-examples.md) · [独立 MCP](docs/industry-mcp.md) · [工作原理](#工作原理) · [实验结果](#实验结果) · [项目模块](#项目模块) · [界面实拍](#界面实拍)

不安装也可以直接看首页全貌：[桌面整页](docs/assets/showcase-full.webp?raw=1) · [手机整页](docs/assets/showcase-mobile.webp?raw=1)。

## 在 Windows 打开网页

**FinGraghAgent = Pi + 知识图谱 MCP + 量化工具。** [研究对话](http://127.0.0.1:8000/chat)是它的网页客户端。消息由 Pi 接收，Pi 选择工具并生成回答，网页展示回复和图表。[案例工作台](http://127.0.0.1:8000/#agent)可以离线查看归档数据，离线查询不代表 Agent 的回答。

网页在本机运行。只看离线工作台需要 **Python 3.11+**；要与 Agent 对话，还要按下文安装 **Node.js 22.19+** 和 Pi 依赖。

1. [下载当前演示分支 ZIP](https://github.com/6Youngior/knowledgeGraph/archive/refs/heads/dot/fingragh-course-polish.zip) 并解压，或使用已同步此版本的本地仓库。
2. 在包含 `start.ps1` 的目录打开 PowerShell。首次运行：

   ```powershell
   if (-not (Test-Path '.venv\Scripts\python.exe')) { python -m venv .venv }
   .\start.ps1 -Setup -Check
   ```

3. 检查通过后，按用途选择下面的一种启动方式。保持窗口开启。下文统一使用 8000 端口，如被占用可改用 `.\start.ps1 -Port 8017`，并把下文链接的端口改为 8017。按 **Ctrl+C** 停止服务。

### 启动 Agent 对话

安装 **Node.js 22.19+** 后，在仓库根目录运行一次：

```powershell
.\.venv\Scripts\python.exe -m pip install -r .\code\requirements-agent.txt
npm ci --prefix .\code\agent
```

首次使用时，复制 `.env.example` 为 `.env`。如果已有 `.env`，直接编辑，不要覆盖。填入支持工具调用的 OpenAI 兼容接口地址 `LLM_BASE_URL`、密钥 `LLM_API_KEY` 和模型名 `LLM_MODEL`；通用兼容接口设置 `LLM_PROVIDER=openai-compatible`。最后开启 `FINGRAPH_WEB_CHAT=1`。不要提交 `.env`。

```powershell
Remove-Item Env:FINGRAPH_OFFLINE -ErrorAction SilentlyContinue
.\start.ps1 -Port 8000
```

打开[研究对话](http://127.0.0.1:8000/chat)，选择研究日，自由输入问题。提交问题会调用你配置的模型服务，可能产生费用。切换研究日会开启新 Pi 会话；网页不继承终端的聊天记录。

### 只看本地归档

没有模型接口时，运行以下命令，打开[案例工作台](http://127.0.0.1:8000/#agent)。可以核对同行业务、财报页码和预测曲线，不调用模型。

```powershell
$env:FINGRAPH_OFFLINE = '1'
.\start.ps1 -Port 8000
```

其他入口：[项目首页](http://127.0.0.1:8000/)查看实验对照和历史案例，[市场监控](http://127.0.0.1:8000/watchlist)查看产业链、板块轮动和资金流。

## 三分钟上手

**在研究对话里试一次追问。** 把研究日设为 2026 年 10 月 12 日，问「寒武纪和海光信息，未来五个交易日谁的累计预测更高？」再追问「如果只看量价，排序会变吗？请给出两家公司属于同一赛道的财报原文和页码。」

**在案例工作台里核对归档。** 下面是同一研究日的历史案例，无需模型即可查看。

<picture>
  <source media="(max-width: 640px)" srcset="docs/assets/workspace-mobile.png">
  <img src="docs/assets/workspace-paper.png" alt="案例工作台：寒武纪与海光信息的五日预测、业务引文与财报页码">
</picture>

1. **先看预测。** 离线启动后，在工作台选择「AI 加速芯片，五日预测谁排前三？」。点「本地对比前两家五日曲线」，对照「量价＋图谱」与「仅量价」。
2. **再看依据。** 点开同行证据，核对是谁、做什么、何时披露，以及财报第几页。把研究日移到披露之前，可以看到后来披露的证据不再出现。财报外链需要联网。
3. **最后看交易账单。** 在[浪潮信息复盘](http://127.0.0.1:8000/#profit-case)里，先看五日预测，再揭晓走势和扣费账单。页面同时保留亏损反例。

## 工作原理

**同一个行业标签，不代表做同一门生意。** 例如，销售整机光模块、供货器件和做激光芯片，是产业链上的不同角色。FinGraghAgent 用财报把关系记成「公司 → 产品或业务 → 行业角色」，同时保留**披露时间、原文引句和页码**。

```text
自然语言问题 + 研究日
  → Agent 选择工具
  → 时序图谱只查当日已披露的关系 → 同行候选 + 财报页
  → 量化工具比较仅量价、量价 + 同行信息 → 五日预测和排序
  → 历史回放单独揭晓实际行情 → 核对预测与扣费模拟
```

Agent 负责选工具、解释结果；五日预测来自 **Qlib Alpha158 与 LightGBM** 的量化流程，不是语言模型现场猜的。工业和市场图谱可以提供更广的参照，**五日排序使用独立的 38 只 A 股研究池**；港股、未上市主体和池外公司不参与该排序。[查看样本覆盖](docs/final/INDUSTRY_COVERAGE.md)

<picture>
  <source media="(max-width: 640px)" srcset="docs/assets/ai-atlas-mobile.webp">
  <img src="docs/assets/ai-atlas.webp" alt="产业图谱：DeepSeek-R1 发布与百度千帆上架是两条不同的记录">
</picture>

## 实验结果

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

按公司、产品和业务关系检索，按研究日过滤披露，并回查原始公告和财报页。同一个 GraphMCP 可通过 stdio 独立接入客户端，不用先开网页或配置模型；也可以直接运行本地样例，查看日期前后两次查询的返回差别。市场图谱另提供产业链、板块轮动和资金观察。

[产业证据 MCP](docs/industry-mcp.md) · [GraphMCP 接口](docs/GraphMCP.md) · [市场监控](docs/MarketWatch.md) · [数据来源与覆盖](docs/market-branch/README.md)

### Agent 与研究工作台

Pi 根据问题选择图谱 MCP 或量化工具，再解释工具结果。需要图表时，Agent 可以把工具数据画在回答里；需要印证业务事实时，可以引用对应的财报原页。离线工作台按选定的案例或参数读取本地数据，可以独立复核预测和披露时间。[近期走势数据口径](docs/agent-market-history.md)

[独立对话界面](site/chat.html) · [对话消息与展示](site/agent-chat.js) · [Pi 会话服务](code/pi_chat.py) · [知识图谱 MCP 实现](code/mcp_server.py) · [服务入口](code/app.py) · [可选 Pi 终端](code/agent/)

### 对比实验与评测

查看同业问答、Codex 直接查档、RAG 对照及历史模拟的原始记录。检索评测看答案和出处，量化评测看预测、基线和扣费结果。

[问答与证据](data/final_benchmark/ANSWER_PROOF.md) · [RAG 对照](data/final_benchmark/RAG_PAIR.md) · [量化结果与基线](data/final_forecast/)

## 演示与复现

[五分钟演示与离线备选路线](docs/final/WEB_DEMO.md) · [技术报告、Poster 与复现材料](docs/final/) · [来源与授权](ATTRIBUTIONS.md)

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
