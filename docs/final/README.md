# FinGragh Agent 期末材料

- [期末汇报](FinGragh-期末汇报.pdf)
- [技术报告](FinGragh-技术报告.pdf)
- [展示讲稿与答辩](TALK.md)
- [历史回放录屏](assets/replay-demo.mp4)

`slides.tex` 沿用本仓库的复旦 Beamer 模板。`report.tex` 是技术报告，`results.tex` 记录两份材料引用的完整研究流程对照结果。浏览器截图来自 2026 年 1 月 6 日的历史回放。[对照题和证据](../../data/final_benchmark/)

## 一键演示与实验复现

在项目根目录运行 `.\fingraph.cmd -Setup -Demo`。下次用 `.\fingraph.cmd -Demo` 即可同时打开终端和网页，回放 2026 年 1 月 6 日的预测。演示使用包内数据，无需模型密钥。

网页的「历史同业」可以对照 2025 年 9 月 30 日与 2026 年 10 月 30 日。切到较晚日期后，瑞芯微出现在同业排序中，右侧可查 2026 年中报第 10 页的量产披露。这一页也可以从终端的 `/peers` 查询用 `/web` 打开。

课程提交用的 `FinGragh-期末复现包.zip` 包含源码、演示、77 份行情序列、299 份财报的逐页文本，以及三轮实验的 22 批原始模型回答。解压后，在根目录用已安装的 Windows Python 3.11 运行以下命令。使用 Conda 时先进入 Python 3.11 环境。

```powershell
python -m venv .fingraph/quant-env
.\.fingraph\quant-env\Scripts\python.exe -m pip install -r code/requirements-quant.txt -c code/requirements-quant-lock.txt
.\.fingraph\quant-env\Scripts\python.exe code/course_release.py verify
```

依赖装好后，验证全程可离线。它会重建首次图谱与补录后的研究图谱，核查财报摘录和手工标注，重新准备三轮对照题并给保存的答卷计分。最后从原行情分别重训两版图谱的五日预测，重跑交易模拟并核对发布文件的 SHA-256。检查日志和新结果写入 `.fingraph/reproduction-check/`。

安装演示依赖后，可用 `.\.venv\Scripts\python.exe code/course_release.py verify-tools` 检查实际的 FinGragh MCP。它复算 18 道题的交易日、涨跌和排序，并逐一检查引用的财报页在披露前不可读取。

解压目录层级较深时，可以将量化环境建在较短的路径下，用该环境的 `python.exe` 运行验证。

维护者可以从已有完整本地归档的仓库生成课程包。在项目根目录运行 `.\.venv\Scripts\python.exe code/course_release.py pack`。它使用当前 Git 提交、原行情快照和已存档的实验回答。

## 编译 PDF

在本目录下用 XeLaTeX 各编译两遍。

```powershell
xelatex -halt-on-error slides.tex
xelatex -halt-on-error slides.tex
xelatex -halt-on-error report.tex
xelatex -halt-on-error report.tex
```

组内分工和互评由成员填入技术报告末节。
