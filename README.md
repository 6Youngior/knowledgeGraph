# FinGragh Agent

FinGragh Agent 在终端回答 AI 产业的股票研究问题。它把财报里的业务关系、近期行情和五日预测接入 Pi，按问题选用工具。用 `/web` 打开同一次研究，可以查看价格曲线、业务图谱和原始财报。

[![观看 FinGragh Agent 的历史回放](docs/final/assets/replay.png)](docs/final/assets/replay-demo.mp4)

## 在终端做研究

Windows 需要 Python 3.11+ 和 Node.js 22.19+。首次安装依赖时运行 `.\fingraph.cmd -Setup -Check -Offline`。使用自己的模型服务时，复制 `.env.example` 为 `.env`，填入模型和密钥。支持工具调用的 OpenAI 兼容接口使用 `LLM_PROVIDER=openai-compatible`，并填写 `LLM_BASE_URL`、`LLM_MODEL` 和 `LLM_API_KEY`。

```powershell
.\fingraph.cmd -AsOf 2026-08-24
```

进入终端后，可以问「天孚通信和新易盛接下来五个交易日谁更强？先看看近期行情，有没有对应的光模块业务依据？」接着输入 `/web` 看这两只股票的曲线和财报。`-AsOf` 为当前终端会话设定资料截止日。看完预测，可以在网页主动揭晓随后发生的行情。

运行 `.\fingraph.cmd -RegisterCommand` 后，重新打开终端即可用 `FinGragh` 启动。Pi 的包、配置和会话保存在项目内。

### 本地模型

也可以在带 Vulkan 显卡的 Windows 电脑上运行 Qwen3，无需模型 API 密钥。

1. 将 llama.cpp 的 Windows x64 Vulkan 版解压到 `.fingraph/local-model/runtime/`，使 `llama-server.exe` 位于这个目录。 [llama.cpp 发布包](https://github.com/ggml-org/llama.cpp/releases/tag/b12927)
2. 将 `Qwen3-8B-Q4_K_M.gguf` 放进 `.fingraph/local-model/`，文件约 5 GB。显存较少时，也可以在这个目录只放约 2.5 GB 的 `Qwen3-4B-Q4_K_M.gguf`。 [Qwen3-8B](https://huggingface.co/Qwen/Qwen3-8B-GGUF/blob/main/Qwen3-8B-Q4_K_M.gguf) · [Qwen3-4B](https://huggingface.co/Qwen/Qwen3-4B-GGUF/blob/main/Qwen3-4B-Q4_K_M.gguf)

```powershell
.\fingraph.cmd -Local -AsOf 2026-08-24
```

启动命令会同时运行本地模型和网页服务，退出终端时关闭两者。省略 `-AsOf` 可用最近归档的行情做研究。

## 离线回放

在项目根目录安装并启动演示。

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

[期末汇报 PDF](docs/final/FinGragh-期末汇报.pdf) · [技术报告 PDF](docs/final/FinGragh-技术报告.pdf) · [讲稿](docs/final/TALK.md) · [源码与编译说明](docs/final/)

[期中汇报](docs/presentation/FinGraph-期中汇报.pdf)

<details>
<summary>期中原型视频</summary>

https://github.com/user-attachments/assets/ec6aabb3-9543-4a88-8c19-6920ac20c110

</details>
