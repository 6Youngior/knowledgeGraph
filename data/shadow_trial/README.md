# 扩窗预测：从交易所报价重新计算

**先看第一笔。** 2026-11-13 收盘生成信号，11-16 收盘模拟买入、11-20 收盘卖出。图谱组合 **−3.87%**，只用价格 **−4.02%**，同池等权 **−5.27%**。少亏不等于赚钱。

原项目的完整 Alpha158 特征与逐日训练权重未随仓库发布。本目录是一套**独立、可重训的收盘价基准**，没有沿用旧预测，没有补造缺失行情。2026-12-12 回看 11-13 至 12-11，不能称为实时业绩或事前盲测。[固定口径](PROTOCOL.md) · [逐日组合结果](public_result.json) · [逐日预测](public_signals.json) · [系数](frozen_model.json)

| 所有已结算研究日 | 图谱 + 价格 | 只用价格 | 同池等权 |
|---|---:|---:|---:|
| 每天另开一笔的平均净收益 | +4.70% | +4.76% | +2.41% |
| T 到 T+5 预测误差 MAE（百分点） | 11.015 | 11.019 | 不预测 |

16 个有重叠的窗口中，图谱组合 8 次盈利，6 次超过价格组合，7 次进出场需复核成交条件。**平均收益不能连乘，也没有证明图谱带来额外收益。** 平价预测 MAE 11.053。12-07 至 12-11 的 5 笔没有完整五日行情，未计入。每日用相同候选池，T+1 至 T+5 只有四段持有收益。上表是可分割份额、按当日收盘价成交的模拟，单边费用 10 bp、每笔至少 5 元；并非券商逐项费用。

## 数据能否接上？

[来源回执](source_receipts.json) 逐股记录交易所 URL、抓取时刻、原响应 SHA-256。新增个股收盘价、原始响应和逐股成交明细仅保留在本地，不随仓库发布。上交所取 kline 的第 5 项，深交所取 picupdata 的第 3 项。访问交易所时序端点得到的是滚动数据，响应字节可能变化；原始响应不随仓库分发。规范化 JSON 摘要见 [closes.sha256](closes.sha256)，用于发现变动，不能代替独立时间戳。

38 只股票均取到新增 21 个交易日。前 20 个重叠交易日的 760 个收盘价，755 个完全一致。澜起科技（688008.SH）10-16 至 10-22 五个交易所收盘价各高 0.20 元，不推测原因。该股停用旧序列，直到 12-11 具备 21 个连续新收盘，才重新参与预测。因此已结算窗口均为 37 只，12-11 当日预测为 38 只。交易所报告价未换算含息总回报，除权除息、固定池幸存者偏差及历史图谱的事后整理都可能影响结果。

## 离线复现

仓库根目录执行，Python 3.11+，仅标准库。第一条从 30,077 条训练观测重训并核对系数与公开文件摘要。第二条只展示指定交易日的预测。默认 archived_derived 是预先推算的历史结果；装入核验后的本地行情后变为 local_recomputed，才是当场计算。预测中的 0.01 表示 1%。

~~~sh
python code/shadow_public.py
python -c "import sys; sys.path.insert(0,'code'); from shadow_public import predict_day; print(predict_day('2026-12-11'))"
python code/test_shadow_trial.py
python code/test_shadow_capture.py
~~~

## 可选：在本地重算全部窗口

交易所历史接口仍覆盖 2026-10-16 至 12-11 时，在仓库根目录执行。联网只发生在第一条，耗时和可用性取决于交易所。请遵守数据源条款，不要发布原始行情。

~~~sh
python code/capture_shadow_quotes.py --out .fingraph/raw-A --count 200
python code/shadow_trial.py pack --raw .fingraph/raw-A --out .fingraph/input-A.json
python code/shadow_public.py --install .fingraph/input-A.json
python code/shadow_trial.py replay
python code/shadow_trial.py predict --as-of 2026-12-11
~~~

重抓时间和响应长度可变，故另核对日期、代码、全部收盘及异常标记的固定摘要，再重算每一笔预测、误差与组合结果并核对摘要。匹配才写入本地 .fingraph/shadow_trial/exchange_closes.json；不可覆盖。若接口滚动淘汰旧数据或发生修订，不能当作原始快照复算，请使用有回执的本地备份。公开版的摘要校验不证明行情真实性，也不等同于重算。

## 后续的事前记录

课程演示前的可选验证见 [12 月 14 日信号、12 月 21 日结算计划](FORWARD_CHECK.md)。这不是已完成的预测或待执行订单。

下面是可选的联网流程，不在网站请求中自动执行。先按交易所日历准备 calendar.json，内容为从 2026-11-13 直到当日的完整交易日字符串数组。仅在上海交易日收盘后、确认两所发布报价后执行。每次使用新目录并保存原始回执，滚动窗口若不再包含重叠期须使用归档源；不可自行补零。以下占位摘要须替换为上一条命令打印的规范化 SHA-256。

~~~sh
python code/capture_shadow_quotes.py --out .fingraph/quotes-A --count 200
python code/shadow_trial.py pack --raw .fingraph/quotes-A --calendar calendar.json --out .fingraph/snapshot-A.json
python code/shadow_trial.py seal --snapshot .fingraph/snapshot-A.json --sha256 SNAPSHOT_A_SHA --out .fingraph/seal-A.json
~~~

**在次日行情产生前独立存证** .fingraph/seal-A.json 和其摘要，预先列明所有日期，记录停牌或缺失造成的失败。五个交易日后更新日历，重复前两条为 B，再执行：

~~~sh
python code/shadow_trial.py settle --seal .fingraph/seal-A.json --commitment SEAL_A_SHA --original .fingraph/snapshot-A.json --snapshot .fingraph/snapshot-B.json --sha256 SNAPSHOT_B_SHA --out .fingraph/result-A.json
~~~

程序核对原始信号能否重建、历史报价是否被改写以及未来日期。程序不能验证外部公布时间或保证交易所接口永久可用；没有独立存证时只可称为未验证的影子模拟。没有下单接口。
