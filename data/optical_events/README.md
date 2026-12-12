# 光互联：同一条产业链，披露的业务并不相同

事件固定为 2026 年截至 11 月 12 日 Coherent Corp. 经 GlobeNewswire 发布的连续四份季度业绩稿。按发布主体、公告类型和日期纳入，不按随后涨跌筛选。财季按发布方财年编号；下表时间为新闻稿页首的美东时间和换算后的上海时间。以**发稿**为观察锚点，不能据此判断市场首次获知、电话会时间或消息是否超预期。

| 原稿（财季） | 美东发稿 | 上海发稿 | 公司披露截点 |
|---|---|---|---|
| [FY2026Q2](https://www.globenewswire.com/news-release/2026/02/04/3232469/11543/en/p.html) | 02-04 16:05 EST | 02-05 05:05 | 02-04 |
| [FY2026Q3](https://www.globenewswire.com/news-release/2026/05/06/3289361/0/en/coherent-corp-reports-third-quarter-fiscal-2026-results.html) | 05-06 16:06 EDT | 05-07 04:06 | 05-06 |
| [FY2026Q4](https://www.globenewswire.com/news-release/2026/08/12/3344051/11543/en/coherent-corp-reports-fourth-quarter-and-full-year-fiscal-2026-results.html) | 08-12 16:05 EDT | 08-13 04:05 | 08-12 |
| [FY2027Q1](https://www.globenewswire.com/news-release/2026/11/04/3395801/0/en/coherent-corp-reports-first-quarter-fiscal-2027-results.html) | 11-04 16:05 EST | 11-05 05:05 | 11-04 |

这是海外同行的综合业绩案例。公司总营收包含其他业务，不能当作光模块收入，更不能转写为 A 股公司的订单。同行业不同环节都可能受影响，组间比较没有未受冲击的因果对照。

## 如何复核一条边

1. 样本是 [证券池](../universe.json) 中光互联的六家 A 股公司；只用它确定研究范围，角色不取自证券池标签。样本池事后确定，有选择和存续偏差。
2. [关系表](relations.json) 人工复核 19 份原始披露中的 26 段文字。用 source_id 连接[原始财报目录](../corpus/documents.jsonl)，核对证券、披露日期、原始版本、PDF SHA-256。逐页按 PDF 物理页码从 1 计数；以 pdftotext -layout 提取对应页，去掉空白后检查摘录是连续子串。表格会拼接相邻单元格，以原页排版为准。原件未随仓库分发，离线测试锁定已审文本，不会重新下载。
3. [事件表](events.json) 独立于公司证据。按上海自然日末查询；事件均在当地开盘前发稿。以交易日历取前一交易日，只用当日及以前已公开的最新**已复核**披露，沿用主图 550 天有效期。部分公司在首个事件仅有 2024 年中报，不能视为全量、实时或当日已知的数据库快照。
4. 每家公司只取一个用于比较的角色，不能解释为独占业务。module 要有整件光模块作为经营产品的直接描述；assembly 是明确的光模块代工服务；component 和 chip 分别指光器件及光芯片业务；research 保留给仅有研发线索的公司，本批没有；unknown 包括证据缺失、过期或业务口径无法区分。后两类不进入任一比较组。

例如，天孚通信[年报第 16 页](https://static.cninfo.com.cn/finalpage/2026-04-08/1225082705.PDF#page=16)描述光零组件和高速光器件；[中报第 12 页](https://static.cninfo.com.cn/finalpage/2026-08-19/1225480328.PDF#page=12)另明确光模块代工服务。8 月 13 日案例仍采用器件角色，11 月才采用代工角色。这是已复核信息变化，不是推断代工起始日。太辰光[年报第 10–11 页](https://static.cninfo.com.cn/finalpage/2026-03-31/1225061015.PDF#page=10)把光模块列在光器件产品表内，无法单独判断整件商业销售口径，保留原文但不分组。

运行 python code/test_optical_event_graph.py 可核对时区、可见日期、来源映射、有效期及角色变化。登记表不存价格或收益。
