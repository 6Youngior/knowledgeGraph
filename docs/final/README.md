# FinGragh Agent 期末材料

- [期末汇报](FinGragh-期末汇报.pdf)
- [技术报告](FinGragh-技术报告.pdf)
- [展示讲稿与答辩](TALK.md)
- [历史回放录屏](assets/replay-demo.mp4)

`slides.tex` 沿用本仓库的复旦 Beamer 模板。`report.tex` 是技术报告，`results.tex` 记录两份材料引用的完整研究流程对照结果。浏览器截图来自 2026 年 1 月 6 日的历史回放。[对照题和证据](../../data/final_benchmark/)

在本目录下用 XeLaTeX 各编译两遍：

```powershell
xelatex -halt-on-error slides.tex
xelatex -halt-on-error slides.tex
xelatex -halt-on-error report.tex
xelatex -halt-on-error report.tex
```

组内分工和互评由成员填入技术报告末节。
