# 课程演示前的一次事前纸面检验

**仅固定实验计划，尚未产生预测。** 使用 [已发布版本](https://github.com/6Youngior/knowledgeGraph/tree/f4100754b39ac2b796c40828d6bbb783ac81c027) 的固定 38 只股票、冻结图谱和收盘价岭回归。图谱增强与纯量价冻结为两组，等权参考。照原 [独立窗口协议](PROTOCOL.md) 执行，不启用额外调参、不换基准、不下真实订单。

| 北京时间 | 操作 |
| --- | --- |
| 12 月 14 日 15:00 后 | 等两所更新，用当日收盘行情生成信号并锁定排序 |
| 12 月 15 日 09:15 前 | 让独立方留存信号的规范化摘要与可核验接收时间 |
| 12 月 15 日收盘 | 纸面按预先固定的规则模拟买入 |
| 12 月 21 日收盘后 | 用 T+5 报价结算；核对早期报价和已留存摘要 |

[上交所交易日历](https://www.sse.com.cn/disclosure/dealinstruc/closed/c/c_20251222_10802510.shtml) · [深交所交易日历](https://www.szse.cn/disclosure/notice/t20251222_618087.html) · [开盘集合竞价规则](https://www.sse.com.cn/lawandrules/sselawsrules2025/stocks/exchange/c/c_20260424_10816482.shtml)。交易日可能调整，执行前复核；如果这一期不满足条件，标明**未完成**，不事后挑选另一天代替。T+1 收盘到 T+5 收盘实际有四段持有收益，不是五段。

## 本地执行

先确认交易所已发布当日完整数据。仓库根目录下的 PowerShell 7（以下命令不调用模型或券商）：

~~~powershell
$plan = Get-Content -Raw data/shadow_trial/forward_2026_12_14.json | ConvertFrom-Json
New-Item -ItemType Directory -Force .fingraph/forward-1214 | Out-Null
ConvertTo-Json -InputObject @($plan.signal_calendar) | Set-Content -Encoding utf8 .fingraph/forward-1214/calendar-A.json
python code/capture_shadow_quotes.py --out .fingraph/forward-1214/quotes-A --count 200
python code/shadow_trial.py pack --raw .fingraph/forward-1214/quotes-A --calendar .fingraph/forward-1214/calendar-A.json --out .fingraph/forward-1214/input-A.json
~~~

将上一步打印的 **Canonical SHA-256** 填入下方。若任何一家报价或回执缺失，停在这里，保留失败原因。不改系统时钟、回执或预测口径。

~~~powershell
$shaA = Read-Host "输入上一条命令的规范化 SHA-256"
python code/shadow_trial.py seal --snapshot .fingraph/forward-1214/input-A.json --sha256 $shaA --out .fingraph/forward-1214/seal.json
~~~

第二天 09:15 前，由独立方记录 **seal 的规范化摘要** 及可核验接收时间。不要上传报价或交易明细。程序本地时间和 Git 作者时间都不足以证明事前公开；没有外部可核验回执时，只能说「历史重算，未独立存证」。不把待确认的回执当成成功。

12 月 21 日确认收盘行情发布后：

~~~powershell
$plan = Get-Content -Raw data/shadow_trial/forward_2026_12_14.json | ConvertFrom-Json
ConvertTo-Json -InputObject @($plan.settlement_calendar) | Set-Content -Encoding utf8 .fingraph/forward-1214/calendar-B.json
python code/capture_shadow_quotes.py --out .fingraph/forward-1214/quotes-B --count 200
python code/shadow_trial.py pack --raw .fingraph/forward-1214/quotes-B --calendar .fingraph/forward-1214/calendar-B.json --out .fingraph/forward-1214/input-B.json
$sealSha = Read-Host "输入实际已独立存证的 seal 规范化摘要"
$shaB = Read-Host "输入最新输入快照的规范化 SHA-256"
python code/shadow_trial.py settle --seal .fingraph/forward-1214/seal.json --commitment $sealSha --original .fingraph/forward-1214/input-A.json --snapshot .fingraph/forward-1214/input-B.json --sha256 $shaB --out .fingraph/forward-1214/result.json
~~~

展示时报告三组扣费收益、图谱与纯量价的百分点差、无法成交或需要核对的情况。涨跌都照实记录。**这是一笔事前纸面观察，不支持宣称存在稳定收益。**
