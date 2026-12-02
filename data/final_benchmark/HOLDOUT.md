# 跨期同业研究新题

## 题目与证据

在 2024 年 10 月 31 日、2025 年 9 月 30 日和 2026 年 10 月 30 日，分别研究 AI 加速芯片、AI 服务器、企业级存储、光芯片、不间断电源和通用大模型。每题给五家候选，合计 18 题、90 次候选判断。候选包括开展该业务的公司，以及提供部件、使用相关设备或处于研发阶段的公司。同类业务在不同日期沿用候选组，因此各题相关。

根据每家公司的归档财报事先确定是否可纳入。证据限研究日及此前 550 天公开的原报告。每家候选在该窗口内至少有一份可读财报。标注的「未纳入」只表示给定材料不足以支持题目定义。瑞芯微早期材料披露独立 AI 算力协处理器在研，2026 年中报披露 RK182X 已量产。这两种表述对应不同的入选结果。[题目、纳入条件与页码](holdout_tasks.json)

## 两组怎样做题

两组共用同一 Codex CLI、模型、推理强度、五日区间收盘价和只读财报档案。图谱辅助组多收到已构建图谱里的公司、引文、报告和页码，线索按证券代码给出。两组均须找出符合指定业务定义的公司，用同一组收盘价计算已发生的五日涨跌，并按涨跌排序。原文档案与提示中均隐藏预先标注的答案。

每个日期六题组成一批，限时 360 秒。两组交替先答，同批按首次运行记录计分。名单、顺序、区间、数值和证据都通过才计作整题答对。程序核对出处和原文字符串后，逐条阅读仍有效的引文及必要的页内上下文，判断它是否支持公司已经经营该业务。引文复核去重后按哈希排序，复核材料隐藏回答组别和是否入选的标注。

只有两组都在该批六题全部答对，才对照总用时、全文工具调用和模型输入。总用时从启动 CLI 到写下答卷，包含服务等待，图谱和档案在此之前已经准备。输入 token 同时报含缓存和未缓存部分。新题测量历史取证与计算，五日预测模型有独立的样本外实验。

## 运行

```powershell
python code/workflow_benchmark.py prepare --study holdout --work .fingraph/final/workflow-holdout
python code/workflow_benchmark.py run --mode matched --work .fingraph/final/workflow-holdout
python code/workflow_benchmark.py score --work .fingraph/final/workflow-holdout
python code/workflow_benchmark.py score --work .fingraph/final/workflow-holdout --citation-review data/final_benchmark/holdout_citations.json --output data/final_benchmark/holdout_results.json
```

`score` 首先生成待复核引文。读取每条的财报和页码，把结论写成 `decisions` 字段中的布尔值字典后，才可生成最终评分。归档原始回答后，准备和评分均可离线运行。
