# FinGragh Agent

在一个历史交易日收盘后，哪些 AI 产业股票可能在接下来的五个交易日里表现更强？FinGragh Agent 把股票排序、历史行情和同业财报放在同一张研究台里。切换日期会重算可见资料，点击「揭晓实际走势」可以对照随后五个交易日的收盘行情。

[![观看 FinGragh Agent 的历史回放](docs/final/assets/replay.png)](docs/final/assets/replay-demo.mp4)

## 开始回放

Windows 需要 Python 3.11+ 和 Node.js 22.19+。第一次运行时，在项目根目录安装并启动演示。

```powershell
.\fingraph.cmd -Setup -Demo
```

装好依赖后，运行 `.\fingraph.cmd -Demo`。终端和浏览器会一起打开 2026 年 1 月 6 日的回放。先看排序和财报，点击「揭晓实际走势」对照结果。演示使用本地数据，无需模型密钥。

想自己选日期时，运行 `.\fingraph.cmd -Offline`，再在终端输入下面两行。

```text
/forecast 2026-01-06
/web
```

日历和时间轴可以切到其他交易日。证据图的连线可以点击，右侧会切换到对应公司的财报摘录和页码。直接输入 `/forecast` 会使用本地最新的交易日，目前为 **2026 年 11 月 12 日**。

在终端输入 `/peers 2023-06-30 光模块`，可查看当时已入图的公司、过去五日涨跌和财报页码。再输入 `/web`，网页会打开同一组候选和日期。也可从网页的「历史同业」直接选业务、公司和日期。

在同业页的财报栏切到「财务」，可以查看所选日期已披露的合并报表。终端可以直接运行 `/financials 2026-10-30 603893.SH`，查询瑞芯微的营收、研发费用和原表页码。

输入 `/peer-financials 2026-08-24 2026-06-30 光模块` 可以比较截至该日已披露中报的同业。终端按归母净利率排序，同时列出过去五日涨跌及出处。

要使用基于 Pi 的对话和 MCP 工具，复制 `.env.example` 为 `.env`，填入自己的模型配置，然后运行 `.\fingraph.cmd`。也可以运行 `.\fingraph.cmd -RegisterCommand`，重新打开终端后用 `FinGragh` 启动。Pi 的包、配置和会话数据保存在项目内。从课程复现包启动时，还能回查同一历史时点的财报全文。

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

[期末汇报 PDF](docs/final/FinGragh-期末汇报.pdf) · [技术报告 PDF](docs/final/FinGragh-技术报告.pdf) · [讲稿](docs/final/TALK.md) · [源码与编译说明](docs/final/)

[期中汇报](docs/presentation/FinGraph-期中汇报.pdf)

<details>
<summary>期中原型视频</summary>

https://github.com/user-attachments/assets/ec6aabb3-9543-4a88-8c19-6920ac20c110

</details>
