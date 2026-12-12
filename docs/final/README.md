# FinGraghAgent 期末材料

## 2026-12-23 期末现场

- 第 16 周周三 **2026-12-23**，**5 分钟展示 + 3 分钟提问**。
- 不准备详细介绍 PPT：现场只讲**小组成员分工 + 一页总体架构/重点**，考察重点是网页 Demo。
- 上台前运行 `.\start.ps1`，提前打开脚本输出的展示页；归档回放不依赖外网或模型 API。
- 技术报告在 elearning 提交，截止第 16 周周日 23:59，预计 **2026-12-27**（以老师通知为准）；详细设计、抽取实验、对照实验、人员分工与组内互评都在报告里。
- 下面的两版详细汇报保留作 Q&A 备份，不作为现场主讲材料。

- [现场讲稿与三道答辩题](TALK.md) · [五分钟网页操作指南](WEB_DEMO.md)。

## 详细备份（Q&A）

- [期末汇报（像素版，备份）](FinGragh-期末汇报-像素版.pdf) · [Beamer 源码](slides-pixel.tex)
- [期末汇报（原版，备份）](FinGragh-期末汇报.pdf)
- [技术报告](FinGragh-技术报告.pdf)
- [历史回放录屏](assets/replay-demo.mp4)

两版详细汇报均基于复旦 Beamer 模板。像素版使用 2026 年 10 月 19 日的历史回放，原版与录屏使用同年 1 月 6 日的回放。`report.tex` 是技术报告，`results.tex` 记录完整的研究流程对照结果。[对照题和证据](../../data/final_benchmark/)

## 研发备用入口（不用于现场展示）

按项目说明在 `.env` 配置模型 API 后，运行 `.\fingraph.cmd -AsOf 2026-10-19`。可以问「高澜股份和中科曙光未来五个交易日哪只更强？有模型分歧也告诉我。结合近期行情和液冷业务说说，给我财报的页码和链接。」可以继续追问只看量价时的判断，再用 `/web` 打开同一组公司的曲线和财报。[启动说明](../../README.md#在终端做研究)

## 网页演示与完整实验复现

从 GitHub 源码 ZIP 解压，按 [Windows 启动步骤](../../README.md#在-windows-打开网页) 安装后运行 `.\start.ps1`，配合 [五分钟演示指南](WEB_DEMO.md)。不需要启动终端 Agent，也不需要模型密钥。源码 ZIP 只包含演示与已归档结果，不含重跑原始实验所需的逐页财报和冻结行情。

网页的「历史同业」可以对照 2025 年 9 月 30 日与 2026 年 10 月 30 日。切到较晚日期后，瑞芯微出现在同业排序中，右侧可查 2026 年中报第 10 页的量产披露。这一页也可以从终端的 `/peers` 查询用 `/web` 打开。

终端可输入 `/peer-financials 2026-08-24 2026-06-30 光模块 300308.SZ,300502.SZ,002281.SZ,300394.SZ,688498.SH`。截至该日，天孚通信的中报已披露，新易盛的中报尚未披露。这条命令同时返回归母净利率、五日涨跌和财报页码。

课程提交用的 `FinGragh-期末复现包.zip` 包含源码、演示、77 份行情序列、299 份财报的逐页文本，以及三轮实验的 22 批原始模型回答。解压后，在根目录用已安装的 Windows Python 3.11 运行以下命令。使用 Conda 时先进入 Python 3.11 环境。

```powershell
python -m venv .fingraph/quant-env
.\.fingraph\quant-env\Scripts\python.exe -m pip install -r code/requirements-quant.txt -c code/requirements-quant-lock.txt
.\.fingraph\quant-env\Scripts\python.exe code/course_release.py verify
```

依赖装好后，验证全程可离线。它会重建两版业务图谱，查验财报摘录及手工标注，给三轮对照的已存答卷重新计分。随后复算五日预测、同行划分对照和两个历史窗口的财务指标对照，核对交易模拟与发布文件的 SHA-256。检查日志和新结果写入 `.fingraph/reproduction-check/`。

复现时也会重建 2,280 条财务观察，核对原表页码、披露日和可对读的摘要金额，并重跑九道同业财务题的两条查询路线。如需通过 MCP 验证 18 道同业题及原页披露日期，须有逐页财报归档，并先用当前 Python 安装 `code/requirements-agent.txt`，再运行 `python code/course_release.py verify-tools`。单独安装网页依赖或只下载源码 ZIP 不满足这个条件。

解压目录层级较深时，可以将量化环境建在较短的路径下，用该环境的 `python.exe` 运行验证。

维护者可以从已有完整本地归档的仓库生成课程包。在项目根目录运行 `.\.venv\Scripts\python.exe code/course_release.py pack`。它使用当前 Git 提交、原行情快照和已存档的实验回答。

## 编译 PDF

在本目录下用 XeLaTeX 各编译两遍。像素版生成 `slides-pixel.pdf`。

```powershell
xelatex -halt-on-error slides-pixel.tex
xelatex -halt-on-error slides-pixel.tex
xelatex -halt-on-error slides.tex
xelatex -halt-on-error slides.tex
xelatex -halt-on-error report.tex
xelatex -halt-on-error report.tex
```

组内分工和互评由成员填入技术报告末节。
