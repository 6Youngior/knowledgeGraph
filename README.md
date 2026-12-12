![FinGragh Agent 课程展示页](docs/assets/showcase.png)

FinGragh Agent 是知识图谱课程项目（选题 5：股票量化情报）的**网页展示端 + 研究工作台**。主入口是网页：一页讲清研究任务、数据、业务图谱、证据、对照实验和归档回放；需要深入操作时进入 `/app` 研究工作台。

[网页展示](#网页展示) · [期末汇报](#期末汇报2026-12-23) · [数据与实验](#数据与实验) · [后端与调试](#后端与调试可选) · [课程展示](#课程展示)

## 网页展示

```powershell
.\start.ps1
```

脚本会打印实际地址。默认端口 8000；如果 `.env` 里配置了 `FINGRAPH_PORT`（本机为 8017），以脚本输出为准；也可以运行 `.\start.ps1 -Port 8000` 强制使用 8000。

- `/`：课程展示主入口。顶部 **向 Agent 提问** 打开同页对话；Evidence 展示图谱工具与 BM25 查档对照；Replay 进行离线回放。
- `/app?view=forecast`：完整研究工作台，默认进入归档回放。
- 不开网页对话也可完整查看证据、预测与回放；归档无需外网或模型密钥。
- 回放使用两个案例：`2026-10-19` 液冷（高澜股份 / 中科曙光）与 `2026-08-24` 光模块（天孚通信 / 新易盛）。

页面源码在 [site/](site/)；设计说明见 [site/DESIGN.md](site/DESIGN.md)。

### 在网页和 Agent 对话（可选开启）

将 `.env.example` 复制为 `.env`，配置你自己选择的兼容模型服务：
`LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL`，然后设 `FINGRAPH_WEB_CHAT=1`。
重新运行 `.\start.ps1`，按它打印的本机地址打开网页，点「向 Agent 提问」。
需要模型服务支持工具调用，只支持本机同源网页。不要把带密钥的 `.env` 提交到 GitHub。
`FINGRAPH_OFFLINE=1` 时对话关闭，归档仍可展示。**启动网页不会调用模型，提交问题才会。**

在同一个研究日可以连续追问；换研究日会开启新对话，避免把一个时间点的证据带到另一个。
五日预测读取该研究日归档，扣费回测为历史模拟，不是实时交易或收益保证。

## 期末汇报（2026-12-23）

- 时间：第 16 周周三 **2026-12-23**，**5 分钟展示 + 3 分钟提问**。
- 形式：不准备详细介绍 PPT，只讲**小组成员分工 + 一页总体架构/重点**；考察重点是现场 Demo。
- 现场：上台前运行 `.\start.ps1`，提前打开脚本输出的展示页；Demo 使用本地归档，不依赖外网或真实模型 API。
- 报告：详细设计、数据构造、抽取实验、全部对照实验、人员分工与组内互评放在技术报告里，于 elearning 提交；截止第 16 周周日 23:59，预计 **2026-12-27**（以老师通知为准）。
- 详细版汇报保留作 Q&A 备份；现场以网页 Demo 为主。

## 数据与实验

- **38 只 AI 相关 A 股。** 研究范围包括芯片设计与制造、算力基础设施和 AI 软件。约 5 万条股票日线，发布 207 个交易日的五日预测。[预测与回测](data/final_forecast/)
- **299 份归档财报。** 同业查询使用 391 条带日期的业务证据，覆盖 73 组公司与细分业务关系；另有 2,280 条合并报表观察，每项可回查原表页码。[构建与抽取核查](data/final_graph/)
- **18 道历史同业新题。** 首次只查图谱答对 2 道；Codex 直接查财报答对 17 道；同一模型先读图谱线索再查财报答对 18 道。两组均全对的两批，全文工具调用从 107 次降至 88 次。[逐题证据与 RAG 对照](data/final_benchmark/)
- **9 道同业财务题。** 首轮图谱工具答对 7 道，BM25 答对 8 道；共同答全的七题分别核查 65 页和 118 页。[同业财务对照](data/final_benchmark/PEER_FINANCIAL.md)
- **两段历史回放。** 2025 年图谱组模拟净收益 **+113.50%**（最大回撤 −28.14%），2026 年 **+37.66%**（最大回撤 −38.49%）。2026 年随机重排同行的最高收益也达到 +36.66%。这是历史回测，不保证未来，也不构成投资建议。[完整评测](data/final_forecast/README.md)

## 后端与调试（可选）

<details>
<summary>终端 Agent、离线回放与复现命令</summary>

网页是主入口；终端保留为 Agent 后端与调试入口。Windows 需要 Python 3.11+ 和 Node.js 22.19+。首次安装依赖时运行 `.\fingraph.cmd -Setup -Check -Offline`。终端对话使用模型 API；只做课程展示或归档回放时不需要配置。首次配置真实模型时，把 `.env.example` 复制为 `.env`，填写密钥和模型。`.env` 由 Git 忽略。

```powershell
.\fingraph.cmd -Check
.\fingraph.cmd -AsOf 2026-08-24
```

进入终端后，可以问「天孚通信和新易盛接下来五个交易日谁更强？先看看近期行情，有没有对应的光模块业务依据？」接着输入 `/web` 看这两只股票的曲线和财报。

离线回放：

```powershell
.\fingraph.cmd -Setup -Demo
.\fingraph.cmd -Demo
```

浏览器会打开课程展示页，终端保留为 Agent 后端；页面默认展示 2026-10-19 的液冷案例，可切换候选并点击「揭晓实际走势」。回放读取已归档结果，无需模型 API。

想自己选日期时，运行 `.\fingraph.cmd -Offline`，再在终端输入：

```text
/forecast 2026-01-06
/web
```

终端还提供 `/peers`、`/peer-financials`、`/financials` 等历史同业命令；对应的网页入口在 `/app` 的「历史同业」和「股票研究」视图。

不调用模型也能比较同日同行、财报依据和量价基线。在离线终端输入：

```text
/compare 2026-10-19 液冷设备与系统 300499.SZ,603019.SH
/web
```

`/compare` 仅查看该日已披露的证据和已归档的预测，不读取事后走势；`/web` 在同一日期和候选范围打开研究工作台。

</details>

## 目录

| 目录 | 内容 |
| --- | --- |
| [site/](site/) | 课程展示页：静态 HTML/CSS/JS，含 Problem / Method / Evidence / Replay / Reproduce |
| [code/agent/](code/agent/) | Pi 终端入口和研究命令 |
| [code/](code/) | 财报处理、图谱、预测模型、MCP 与 Web API |
| [data/](data/) | 公告目录、图谱、行情、模型结果和评测 |
| [visualization/](visualization/) | React 研究工作台，使用 ECharts 和 React Flow |
| [docs/](docs/) | 课程资料、技术报告、汇报源码与开发说明 |

## 课程展示

- **课程展示页**：运行 `.\start.ps1`，打开脚本输出的地址；源码在 [site/index.html](site/index.html)。
- [技术报告 PDF](docs/final/FinGragh-技术报告.pdf)
- [期末汇报 PDF（像素版）](docs/final/FinGragh-期末汇报-像素版.pdf) · [原版汇报](docs/final/FinGragh-期末汇报.pdf)
- [源码、编译与讲稿](docs/final/)
- [期中汇报](docs/presentation/FinGraph-期中汇报.pdf)

<details>
<summary>期中原型视频</summary>

https://github.com/user-attachments/assets/ec6aabb3-9543-4a88-8c19-6920ac20c110

</details>
