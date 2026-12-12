![FinGragh Agent](docs/assets/fingragh-agent-cover.svg)

FinGragh Agent 是一个带金融知识图谱记忆的研究智能体。它把财报里的业务关系、近期行情和五日预测接入 Pi，按问题选用工具。课程项目的主展示入口是网页：一页讲清问题、方法、证据和回放，也可以进入完整研究工作台查看价格曲线、业务图谱和原始财报。

[网页展示](#网页展示) · [终端 Agent](#终端-agent后端) · [离线回放](#离线回放) · [课程展示](#课程展示)

![课程项目网页展示](docs/assets/showcase.png)

## 网页展示

运行 `.\start.ps1`，脚本会打印实际地址。默认端口为 8000；如果 `.env` 里设置了 `FINGRAPH_PORT`（当前本机为 8017），以输出为准。也可以运行 `.\start.ps1 -Port 8000` 强制使用 8000。启动后打开脚本输出的展示页地址。

- `/`：课程项目展示页。包含研究任务、财报证据、18 道历史同业题的对照、五日预测的边界，以及一个可切换候选、揭晓真实走势的归档回放。
- `/app?view=forecast`：完整研究工作台，默认进入归档回放。
- 展示页只读取本地归档，**不调用真实 LLM API**，无需模型密钥。回放使用 2026-10-19（液冷）与 2026-08-24（光模块）两个案例。

页面源码在 [site/](site/)；设计说明见 [site/DESIGN.md](site/DESIGN.md)。

## 终端 Agent（后端）

网页展示是主入口；终端保留为 Agent 后端与调试入口。Windows 需要 Python 3.11+ 和 Node.js 22.19+。首次安装依赖时运行 `.\fingraph.cmd -Setup -Check -Offline`。终端对话使用模型 API；只做课程展示或归档回放时不需要配置。首次配置真实模型时，把 `.env.example` 复制为 `.env`，在 `.env` 填写密钥和模型。使用支持工具调用的 OpenAI 兼容服务时，设置 `LLM_PROVIDER=openai-compatible`，并填写对应的 `LLM_BASE_URL`、`LLM_MODEL` 和 `LLM_API_KEY`。`.env` 由 Git 忽略。

```powershell
.\fingraph.cmd -Check
.\fingraph.cmd -AsOf 2026-08-24
```

进入终端后，可以问「天孚通信和新易盛接下来五个交易日谁更强？先看看近期行情，有没有对应的光模块业务依据？」接着输入 `/web` 看这两只股票的曲线和财报。`-AsOf` 为当前终端会话设定资料截止日。看完预测，可以在网页主动揭晓随后发生的行情。

运行 `.\fingraph.cmd -RegisterCommand` 后，重新打开终端即可用 `FinGragh` 启动。Pi 的包、配置和会话保存在项目内。

## 离线回放

在项目根目录安装并启动演示。

```powershell
.\fingraph.cmd -Setup -Demo
```

装好依赖后，运行 `.\fingraph.cmd -Demo`。浏览器会打开课程展示页，终端保留为 Agent 后端；页面里的回放默认展示 2026-10-19 的液冷案例，可切换候选并点击「揭晓实际走势」。回放读取已归档的分析结果，无需模型 API。

[![观看 FinGragh Agent 的历史回放](docs/final/assets/replay.png)](docs/final/assets/replay-demo.mp4)

想自己选日期时，运行 `.\fingraph.cmd -Offline`，再在终端输入下面两行。

```text
/forecast 2026-01-06
/web
```

日历和时间轴可以切到其他交易日。证据图的连线可以点击，右侧会切换到对应公司的财报摘录和页码。直接输入 `/forecast` 会使用本地最新的交易日，目前为 **2026 年 11 月 12 日**。

在终端输入 `/peers 2023-06-30 光模块`，可查看当时已入图的公司、过去五日涨跌和财报页码。再输入 `/web`，网页会打开同一组候选和日期。也可从网页的「历史同业」直接选业务、公司和日期。

在同业页的财报栏切到「财务」，可以查看所选日期已披露的合并报表。终端可以直接运行 `/financials 2026-10-30 603893.SH`，查询瑞芯微的营收、研发费用和原表页码。

输入 `/peer-financials 2026-08-24 2026-06-30 光模块` 可以比较截至该日已披露中报的同业。终端按归母净利率排序，同时列出过去五日涨跌及出处。

从课程复现包启动时，还能回查同一历史时点的财报全文。

## 数据与实验

- **38 只 AI 相关 A 股。** 研究范围包括芯片设计与制造、算力基础设施和 AI 软件。量化数据约 5 万条股票日线，发布了 207 个交易日的五日预测。[预测与回测](data/final_forecast/)
- **299 份归档财报。** 同业查询使用 391 条带日期的业务证据，覆盖 73 组公司与细分业务关系。另有 2,280 条合并报表观察，每项可回查原表页码。[构建与抽取核查](data/final_graph/)
- **18 道历史同业新题。** 首次只查图谱答对 2 道。Codex 直接查财报答对 17 道，同一模型先读图谱线索再查财报答对 18 道。两组均全对的两批，全文工具调用从 107 次降至 88 次。查档发现的业务证据已补入现在的研究图谱。[逐题证据与 RAG 对照](data/final_benchmark/)
- **9 道同业财务题。** 首轮图谱工具答对 7 道，BM25 答对 8 道。共同答全的七题分别核查 65 页和 118 页。[同业财务对照](data/final_benchmark/PEER_FINANCIAL.md)

2025 和 2026 两段回放都比较了量价、同行图谱和财务指标。财务指标在两段都未改善五日排序。2026 年细分图谱组的模拟净收益为 +37.66%，五次随机重排同行的最高收益也达到 +36.66%。[完整评测](data/final_forecast/README.md)

## 目录

| 目录 | 内容 |
| --- | --- |
| [code/agent/](code/agent/) | Pi 终端入口和研究命令 |
| [code/](code/) | 财报处理、图谱、预测模型、MCP 与 Web API |
| [data/](data/) | 公告目录、图谱、行情、模型结果和评测 |
| [visualization/](visualization/) | React 研究台，使用 ECharts 和 React Flow |
| [docs/](docs/) | 课程资料与开发说明 |

## 课程展示

网页展示：运行 `.\start.ps1`，打开脚本输出的展示页地址。

[期末汇报 PDF（像素版）](docs/final/FinGragh-期末汇报-像素版.pdf) · [原版汇报](docs/final/FinGragh-期末汇报.pdf) · [技术报告 PDF](docs/final/FinGragh-技术报告.pdf) · [源码、编译与讲稿](docs/final/)

[期中汇报](docs/presentation/FinGraph-期中汇报.pdf)

<details>
<summary>期中原型视频</summary>

https://github.com/user-attachments/assets/ec6aabb3-9543-4a88-8c19-6920ac20c110

</details>
