# 图谱辅助查档回归试验

这轮复用原来 12 道题，检查能否补回首次实验中漏掉的公司。题目和标注已经公开，所得结果用于回归验证。

两组都用同一 Codex CLI、同一模型与推理强度、同样的两端收盘价、同一个可查全文的财报档案，以及相同的答卷格式。图谱辅助组额外收到从时序图谱取出的公司、财报 ID、页码和引文。线索按证券代码排列，省去涨跌值和名次。两组都可以读原始财报，辅助组需要查找缺少有效线索的候选。没有图谱线索只表示图谱暂时没有收录。

仍按四个日期分批，每批限时 240 秒。两组按日期交替先答，计入首次完成的批次。整题通过需要公司名单、原文和页码、行情起止日、五日涨跌和顺序全部正确。速度、工具调用次数与模型输入 token 只在两组该批题均完整答对时做对照。时序图谱和原始财报解析的准备开销需结合具体运行环境看待。

```powershell
python code/workflow_benchmark.py prepare --include-guided --work .fingraph/final/workflow-matched
python code/workflow_benchmark.py run --mode matched --work .fingraph/final/workflow-matched
python code/workflow_benchmark.py score --work .fingraph/final/workflow-matched --output .fingraph/final/workflow-matched/scored.json
```
