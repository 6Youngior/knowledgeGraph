# FinGraghAgent

**人工智能行业股票 Lab。** 「寒武纪未来五天会涨吗？」「AI 加速芯片里，哪些公司值得关注？」查财报、找同行、跑预测。有疑问，接着问。每条业务关系都可以点回当时已披露的财报原页。

![FinGraghAgent 网页封面：从财报证据到五日预测](docs/assets/cover.png)

[查看整页实拍（桌面）](docs/assets/showcase-full.webp) · [查看整页实拍（手机）](docs/assets/showcase-mobile.webp) · [芯片同行排序实拍](docs/assets/shortlist.webp)

《知识图谱》课程项目「股票量化情报」。从「向 Agent 提问」进入工作台。

<details>
<summary>看研究台截图：寒武纪、海光信息和财报证据</summary>

![暖纸底研究台：可切换预测与量价，各曲线末端直接标注公司和数值](docs/assets/workspace-paper.png)

</details>

**[A 股与港股市场图谱 · 产业链和 GraphMCP](docs/market-branch/README.md)** · [99 家公司披露清单](docs/market-branch/coverage.md) · [下载 Word 版](docs/market-branch/FinGraph-分支开发说明.docx)

[市场图谱与自选](docs/MarketWatch.md) · 启动后打开 `/watchlist`，查产业链、板块关联、资金和历史轮动。默认使用归档，联网报价需主动请求。

[原始行情研究与五个 GraphMCP 工具](docs/GraphMCP.md)

## 在 Windows 打开网页

克隆仓库或将 GitHub 的源码 ZIP 解压到普通目录，再打开 PowerShell，进入包含 `start.ps1` 的目录。需要 Python 3.11+。首次使用请先联网装依赖；已有可用环境时可跳过创建与安装：

```powershell
python -m venv .venv
.\start.ps1 -Setup -Check
```

断网演示前启动，并打开终端打印的本机地址：

```powershell
$env:FINGRAPH_OFFLINE = '1'
.\start.ps1
```

**不用打开 Pi，不需要模型密钥。** `-Check` 会试导入依赖，检查沪港时区数据、本地文件和端口，不启动服务、不调用模型。若提示缺少依赖或时区数据（`tzdata`），请联网重跑 `.\start.ps1 -Setup -Check`。端口被占用可试 `.\start.ps1 -Port 8017`。财报引用在档案中可看，点击外部原文链接需要网络。要恢复真实模型，结束服务后在同一窗口运行 `Remove-Item Env:FINGRAPH_OFFLINE -ErrorAction SilentlyContinue`，再重新启动。

1. 选 AI 芯片、服务器、光模块或模型应用案例；比较两种预测曲线，点击财报页核查依据。
2. 拖动披露时间轴，确认 8 月 19 日新增的证据在拖回 8 月 18 日时同步消失。另可对照 [DeepSeek-R1 的发布与海光适配档案](docs/assets/event-proof.webp)，区分事件发生、新闻披露和证据进入归档。
3. 点「揭晓实际走势」再和预测比；浏览器此前不会请求实际结果。

**开启真实对话：** 复制 `.env.example` 到 `.env`，配置支持工具调用的 OpenAI-compatible 接口（`LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL`），设 `FINGRAPH_WEB_CHAT=1`，重新运行 `start.ps1`。模型只在提交问题时调用。同一天可以追问；切日期就新开对话。没有配置时只显示离线工具及归档，不生成模拟聊天答案。聊天仅允许本机访问，勿提交 `.env`。行业筛选先按当日图谱找齐候选，再对整个候选池分别比较图谱和纯量价的五日排名；有缺失会列出。

## 老师的两个问题

### 同一道题，图谱比 RAG 少翻了几页？

例如光模块同业题，图谱和 BM25 都答对，图谱查 **9 页**，BM25 查 **34 页**。网页可展开核对 9 页原文；旧 BM25 归档只保留总数。两组既换了选同行的方法，也换了查表方式。[固定三家同行和业务引文后重算](data/final_benchmark/F02_REPLAY.md)，预建财务表核对 **9 页**，临时查表核对 **12 页**。不能把原来相差的 25 页都归功于图谱。

- **9 道同业财务题：** 同一批财报、同一披露时点。图谱工具首轮 **7/9**；BM25 检索加核对原表 **8/9**。双方都答对的 7 题，去重核查 **65 vs 118 页**。这里比的是整套流程在查询时核对的页数，没算建库成本、耗时或费用。
- **另 12 道生成式 RAG 对照：** 冻结的 BM25+LLM 答卷 **10/12**，首轮图谱工具 **8/12**；保留 RAG 答卷，再用当时可见的图谱候选补漏并重算，得到 **11/12**。这是旧题的事后回放，不是假装又跑了一次独立模型，也不等同 API 费用。

[光模块对照实拍](docs/assets/f02-proof.webp) · [21 题逐题证据](data/final_benchmark/ANSWER_PROOF.md) · [财务题对照与原页](data/final_benchmark/PEER_FINANCIAL.md) · [生成式 RAG 逐题复核](data/final_benchmark/RAG_PAIR.md)

### 能不能投资赚钱？

**这段历史模拟赚了钱，还不能把收益归因于图谱。** 在 2026-11-13 至 12-11 的延伸检验里，用五个换仓起点分别模拟，图谱组扣费后五条路径均盈利，但只有三条跑赢仅用收盘价的模型。按日拆分净值变化，有四条路径在同池涨幅最大的两天以外合计亏损。五条路径使用同一段行情，不是五次独立验证。[完整模拟账本](data/shadow_trial/ACCOUNT_LEDGER.md)

另一次旧实验中，2026 年同池同规则的补录图谱组扣费净收益是 **+37.66%**，仅量价是 **+6.73%**；但 2025 年图谱落后于量价，2026 年一次模拟随机置换也达 **+36.66%**，两年的五日排序改善区间都跨零。

用初版公开逐日信号复查：10 bp 单边费用下五个换仓起点中三个盈利；只比等长完整持仓后，中位收益为负。这组压力测试与上面的 Qlib 原模拟是两种不同的实验。

[原模拟、费用与最大回撤](data/final_forecast/) · [换仓起点和费用压力测试](data/final_forecast/SIGNAL_STRESS.md)

## 样本和覆盖

固定的 **38 只国内 AI 产业链 A 股**，覆盖寒武纪、海光信息的计算芯片，浪潮信息、工业富联的服务器，中际旭创的光互联及科大讯飞、金山办公的应用。阿里、腾讯是港股参照，不进 A 股量化池。

截至 2026-11-12，归档含 **299 份财报、49,814 条证券日线**。补齐工业富联、神州数码中报后，38 只都有至少一条有效业务边；31 个细分业务仅 16 个有至少两家公司。有证据不等于有收益，固定研究池也不代表全行业。

```powershell
python code/audit_industry_coverage.py --as-of 2026-11-12
```

[覆盖审计与缺口](docs/final/INDUSTRY_COVERAGE.md) · [行业参照与扩池候选](docs/final/INDUSTRY_WATCHLIST.md) · [构图与财务抽取](data/final_graph/) · [逐边溯源与原件核验](data/final_graph/LINEAGE.md)

## 实现和复现

```text
网页研究台 → 本机 FastAPI → 模型选择只读工具
              ├─ 时序图谱、财报 → 同行业务、净利率与原文页
              ├─ Qlib Alpha158 + LightGBM → 五日预测与量价基线
              └─ 历史回测 → 扣费收益、回撤、基准及压力测试
```

- [网页](site/) · [对话和工具](code/research_chat.py) · [FastAPI](code/app.py) · [归档数据](data/)
- [光通信事件研究](docs/final/OPTICAL_EVENTS.md)：用财报拆分产业链角色，先冻结事前对照，再单独揭晓历史收益。
- [产业图谱](data/ai_atlas/README.md)：网页 Method 区可按公司、产品和披露日查证据。归档快照覆盖 67 个主体；池外 A 股、港股和未映射主体独立展示，不参与 38 只 A 股预测。
- [产业证据 MCP](docs/industry-mcp.md)：网页与 stdio 查询同一批带日期和出处的关系，可对照发布、上架和业务披露；图谱未覆盖的子问可按证券和原公告补查正文。[同源公告找页测试](data/ai_atlas/disclosure_retrieval_audit.json) 同时记录图谱命中和未收录时的全文检索优势。
- [浪潮信息历史案例](data/final_forecast/PROFIT_CASE.md) · [桌面实拍](docs/assets/profit-demo.webp) · [手机宽度](docs/assets/profit-demo-mobile.webp)：网页揭晓模拟账单，也能检查全部八笔及亏损反例。
- [Pi 公开搜索](code/agent/README.md)：可选本机 Open WebSearch，确认关键词后才查今天的公开消息，不向历史回放提供搜索结果；网页搜索不因此开启。
- [五分钟现场路线](docs/final/WEB_DEMO.md) · [期末材料及离线复现](docs/final/)：技术报告、原始答卷、演示和实验重跑命令。课程现场为 2026-12-23，5 分钟 Demo + 3 分钟提问。
- [设计说明](site/DESIGN.md) · [来源与授权](ATTRIBUTIONS.md)

### 在终端做研究

网页是主入口。[Pi 终端](code/agent/)只作可选开发入口：`.\fingraph.cmd -Setup -Demo`。可选 React 工作台的构建命令是在 `visualization` 中执行 `npm ci` 和 `npm run build`，不影响首页研究台。
