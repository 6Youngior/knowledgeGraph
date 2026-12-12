# 课程展示页

FinGragh Agent 的课程项目网页展示端：静态叙事 + 本地归档回放。

## 运行

在仓库根目录：

```powershell
.\start.ps1
```

脚本会打印实际端口。默认是 8000；如果 `.env` 里设置了 `FINGRAPH_PORT`（本机为 8017），或使用 `.\start.ps1 -Port 8000`，以输出为准。

- 展示页：`http://127.0.0.1:<端口>/`
- 完整研究工作台：`http://127.0.0.1:<端口>/app?view=forecast`
- API 健康检查：`http://127.0.0.1:<端口>/api/health`

展示页只读取本地归档，**不调用真实 LLM API**，不需要模型密钥。`/app` 的实时抽取等能力需要另行配置，课程演示不依赖它。

## 文件

| 文件 | 内容 |
|---|---|
| `index.html` | 页面结构：Hero、Problem、Method、Evidence、Replay、Reproduce |
| `style.css` | 暖纸/墨线/红笔视觉系统与响应式 |
| `app.js` | 回放案例、预测/实际 SVG 图、候选与同行证据切换 |
| `img/` | 真实工作台截图 |
| `fonts/` | Fraunces、Research Serif、IBM Plex Mono |
| `licenses/` | 字体 OFL 许可证 |
| `DESIGN.md` | 视觉方向、结构、交互与数据口径 |

## 数据接口

- `GET /api/forecast/dates`
- `GET /api/forecast/{date}`
- `GET /api/forecast/{date}/outcome`
- `GET /api/stocks/business-context?as_of={date}&symbols={symbols}`

默认案例：`2026-10-19`，高澜股份（300499.SZ）与中科曙光（603019.SH），共同业务为液冷设备与系统。第二个案例：`2026-08-24`，天孚通信（300394.SZ）与新易盛（300502.SZ），共同业务为光模块。

## 修改

- 文案与静态数字：`index.html`、`DESIGN.md`。
- 案例：`app.js` 顶部的 `CASES`；每个案例需要 `date`、两只股票、共享业务与关键词。
- 颜色与字号：`style.css` 顶部的 CSS 变量。
- 截图：替换 `img/forecast-workbench.png`，保持真实界面，不使用 mock。

## 验证

```powershell
python -m unittest discover -s code -p 'test_showcase.py' -v
```

浏览器检查（先启动服务，需要 Playwright 与 Edge/Chromium）：

```powershell
python code/check_showcase_browser.py
```

检查项：1440/390 宽度无横向溢出、无控制台错误、预测/实际切换、两个案例切换、静态资源与 PDF 可访问。

答辩的两个证据面板都读取本地归档。光模块面板用同一候选切换
2026-08-18 / 2026-08-19，展示披露时间如何改变入选名单；回测面板来自
`data/final_forecast/filing_forecast_experiment.json`，可在 2025、2026 窗口间切换。
回放区只在点击「揭晓实际走势」后请求实际值。外部财报原文链接需要联网，
但面板内的引文、页码和回放不需要外网。

现场只需要网页：回放中的候选栏并排给出同一研究日的「仅量价」与「量价 + 同业图谱」第五日预测排序，并可在网页内查看证据与揭晓实际走势。无需打开 Pi 终端。

「向 Agent 提问」经本机 FastAPI 调用配置的模型，再由模型选择只读的财报、图谱、预测和量化工具。可以在同一研究日追问；切日期清空对话。没有配置时明确显示仅归档回放可用，不生成假答案。主对照是同业财务题的图谱工具与 BM25；同模型加图谱线索的结果放在补充对照。
