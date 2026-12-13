# FinGraghAgent

**从财报证据到五日预测。** 面向人工智能产业链的股票研究 Agent。你可以问「寒武纪未来五个交易日怎么看？」也可以问「哪些公司真在做光模块，依据是什么？」Agent 先按研究日查当时已披露的资料，再调用量化工具比较预测和基线。业务判断可以点回财报原页。

![FinGraghAgent 网页封面：从财报证据到五日预测](docs/assets/cover.png)

[Windows 快速启动](#在-windows-打开网页) · [三分钟上手](#三分钟上手) · [工作原理](#工作原理) · [实验结果](#实验结果) · [模块与分工](#模块与分工) · [桌面实拍](docs/assets/showcase-full.webp) · [手机实拍](docs/assets/showcase-mobile.webp)

## 在 Windows 打开网页

**没有配置模型也能演示。** 网页在本机运行，GitHub 上的截图可以直接看，互动功能需要先启动服务。不用打开 Pi 或安装 Node.js。首次安装依赖需要联网和 **Python 3.11+**。

1. [下载当前演示分支 ZIP](https://github.com/6Youngior/knowledgeGraph/archive/refs/heads/dot/fingragh-course-polish.zip) 并解压，或使用已同步此版本的本地仓库。
2. 在包含 `start.ps1` 的目录打开 PowerShell。首次运行：

   ```powershell
   if (-not (Test-Path '.venv\Scripts\python.exe')) { python -m venv .venv }
   .\start.ps1 -Setup -Check
   ```

3. 检查通过后，在同一个窗口启动并保持窗口开着。以后依赖没变，直接从这步开始：

   ```powershell
   $env:FINGRAPH_OFFLINE = '1'
   .\start.ps1
   ```

| 启动后打开 | 可以做什么 |
| --- | --- |
| [项目首页](http://127.0.0.1:8000/) | 看项目介绍、实验对照和历史案例 |
| [Agent 研究工作台](http://127.0.0.1:8000/#agent) | 查证据、看同行排序和预测曲线；配置模型后可自由提问 |
| [市场监控](http://127.0.0.1:8000/watchlist) | 查产业链、板块轮动和资金流 |

地址以终端打印为准。默认端口被占用时，可用 `.\start.ps1 -Port 8017`。终端按 **Ctrl+C** 停止服务。

## 三分钟上手

1. **先看预测。** 到工作台点「直接查证」或「离线查证」，选「AI 加速芯片，五日预测谁排前三？」。打开前两家公司曲线，对照「量价＋图谱」与「仅量价」，再点「揭晓实际走势」。
2. **再看依据。** 点开同行证据，核对是谁、做什么、何时披露，以及财报第几页。把研究日移到披露之前，可以看到后来披露的证据不再出现。财报外链需要联网。
3. **最后看交易账单。** 在[浪潮信息复盘](http://127.0.0.1:8000/#profit-case)里，先看五日预测，再揭晓走势和扣费账单。页面同时保留亏损反例。

<details>
<summary>开启网页自由对话</summary>

复制 `.env.example` 为 `.env`，填入支持工具调用的 OpenAI 兼容接口：`LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL`，并设置 `FINGRAPH_WEB_CHAT=1`。停止当前服务，在同一窗口运行：

```powershell
Remove-Item Env:FINGRAPH_OFFLINE -ErrorAction SilentlyContinue
.\start.ps1
```

模型只在提交问题时调用。同一研究日可以追问，切换研究日会开启新对话。没配模型时仍可用归档和查证工具，但不会生成模拟聊天答案。不要提交 `.env`。

</details>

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

## 实验结果

| 要回答的问题 | 实测结果 | 结论边界 |
| --- | --- | --- |
| **比文本检索少翻多少页？** | 双方都答对的 7 道同业题，图谱流程核查 **65 页**，BM25 流程 **118 页**。 | 首轮全部 9 题分别答对 **7/9 和 8/9**。页数是整条流程的结果，不等于图谱单独贡献或 API 省费。 |
| **历史上有没有算得准、扣费后赚钱的案例？** | 浪潮信息 2026-04-07：图谱组预测五日 **+2.27%**，实际 **+14.34%**；按归档价格模拟一笔，扣费后 **+517.94 元（+8.26%）**。 | 这是事后选例，两种模型都看对方向、都低估幅度。不能推断未来收益，也不能归因于图谱；同股另有亏损反例。 |

<details>
<summary>展开实验口径与原始记录</summary>

- **光模块案例：** 图谱流程核验 9 页，旧 BM25 记录 34 页。固定三家同行和业务引文再对照，预建表核验 9 页，临时读表核验 12 页。[逐页复核](data/final_benchmark/F02_REPLAY.md) · [9 题明细](data/final_benchmark/PEER_FINANCIAL.md)
- **生成式 RAG：** 另一组 12 题，冻结的 BM25+LLM 答卷 10/12；图谱首轮 8/12；对旧答卷补图谱线索并重算后 11/12。不是独立重跑模型。[复核记录](data/final_benchmark/RAG_PAIR.md)
- **盈利与亏损：** [单股账单与反例](data/final_forecast/PROFIT_CASE.md) · [跨期结果和量价基线](data/final_forecast/) · [换仓与费用压力测试](data/final_forecast/SIGNAL_STRESS.md) · [延伸回测账本](data/shadow_trial/ACCOUNT_LEDGER.md)。2025 年旧模拟图谱组未跑赢量价；延伸检验五条路径有三条胜过仅收盘价模型，且共享同一段行情。

</details>

## 模块与分工

### 01 / 项目原型与整体协调 · 组长

负责整体设计与集成、网页入口和前端设计，以及 Agent 调用量化工具的接口。建议从本页的系统图和快速启动开始，再看 [FastAPI 入口](code/app.py) 与 [网页源码](site/)。

### 02 / 知识图谱与 Graph MCP · 成员一

负责扩充数据、核对业务关系和披露日期、维护 Graph MCP 接口。[产业证据 MCP](docs/industry-mcp.md) · [市场 GraphMCP](docs/GraphMCP.md) · [市场图谱来源与覆盖](docs/market-branch/README.md) · [市场监控](docs/MarketWatch.md)

### 03 / Agent 与交互界面 · 成员二

负责网页对话窗口、消息和证据渲染、图表与交互体验。[网页对话](site/research-chat.js) · [后端对话与工具](code/research_chat.py) · [可选 Pi 终端](code/agent/)

### 04 / 对比实验与评测 · 成员三

负责评测 FinGraghAgent、组织 Codex 与 RAG 对照，核对答题、证据和回测口径。[逐题证据](data/final_benchmark/ANSWER_PROOF.md) · [RAG 对照](data/final_benchmark/RAG_PAIR.md) · [量化结果与基线](data/final_forecast/)

### 05 / Poster 与技术报告 · 成员四

负责制作 Poster、优化课程技术报告，统一图表、数据口径和引用。[期末材料与复现](docs/final/) · [来源与授权](ATTRIBUTIONS.md)

### 06 / 课程展示 · 成员五

负责现场汇报、Demo 演示与答辩准备。[五分钟演示与离线备选路线](docs/final/WEB_DEMO.md) · [桌面实拍](docs/assets/showcase-full.webp) · [手机实拍](docs/assets/showcase-mobile.webp)
