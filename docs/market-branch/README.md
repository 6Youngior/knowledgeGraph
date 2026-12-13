# FinGraph 分支开发说明 · A 股与港股市场图谱

[项目首页](../../README.md) · [Word 版（15 页）](FinGraph-分支开发说明.docx) · [99 家公司披露清单](coverage.md) · [数据来源和更新规则](../MarketWatch.md) · [原始回放方法](../GraphMCP.md)

Zhang-l-i-n 开发分支 `zhang-l-i-n/graphmcp-market-rotation`。本说明以 2026 年 12 月 11 日的归档为例，覆盖从 `dot/fingragh-course-polish` 的起点 `184abb7` 到 [功能提交 e303507](https://github.com/6Youngior/knowledgeGraph/commit/e30350786c98c906fa9b279ca870a411f6694531) 的 10 次功能提交。文档更新于 2026 年 12 月 13 日。

这条分支把股票自选、财报业务、交易对方、资金和事件接到同一个查询流程。以 UPS 板块为例，可以先看板块净流出由哪家公司贡献，再查它的供应商和客户，最后点回公告原页。网页和 GraphMCP 共用底层查询逻辑。

## 1. 启动与演示

在仓库根目录使用 Python 3.11 或更高版本，建议先激活独立虚拟环境。

```bash
python -m pip install -r code/requirements-lock.txt -r code/requirements-agent.txt
python code/app.py
```

打开 [市场图谱与自选](http://127.0.0.1:8000/watchlist)。以下链接需要本地服务已启动。

| 页面 | 可以核对的问题 |
| --- | --- |
| [成分股票](http://127.0.0.1:8000/watchlist) | 搜索科华数据，分别收藏股票和整个 UPS 板块，导出自选 JSON |
| [板块关联](http://127.0.0.1:8000/watchlist?tab=relations&sector=server) | 服务器 8 家，AI 服务器 6 家，共有 6 家。按公司去重后共 8 家，点开查看两份业务依据 |
| [资金流向](http://127.0.0.1:8000/watchlist?tab=flows&sector=ups) | 在 5 日与 20 日之间切换，检查成分数量、逐日金额和个股贡献 |
| [产业链](http://127.0.0.1:8000/watchlist?tab=chain&symbol=002334.SZ) | 从英威腾查上游和下游，切换披露年份，再点击交易方反查 |
| [板块轮动](http://127.0.0.1:8000/watchlist?tab=timing&sector=ups&pool=expanded) | 对比净额与当日、次日和随后 5 日涨跌的相关性，检查有效观测数 |
| [事件驱动](http://127.0.0.1:8000/watchlist?tab=events&symbol=002335.SZ) | 追踪政策、财报或技术事件，核对公开日、关联依据和后续表现 |

自选按股票代码和板块 ID 保存在当前站点的 `localStorage`。更换浏览器、端口或设备时可导入 JSON。GraphMCP 查询自选需显式传入 `symbols`。页面提供同花顺行情、概念和资金等外链，不同步第三方账号或自选。

## 2. 为什么能搜到 8,388 个代码，财报池只有 99 家

**证券名录回答“能选谁”，财报池回答“谁有业务原文”，产业链回答“谁和谁有公开关系”。** 三者分母不同。以下数字均为归档值，代码数不能直接换算成上市公司数。

| 数据 | 覆盖与用途 | 仓库入口 |
| --- | --- | --- |
| 自选名录 | 5,582 个沪深北 A 股代码、1 个沪市存托凭证及 2,805 个香港股本证券代码。8,269 个有多周期涨跌记录 | [证券名录](../../data/market_directory.json) |
| 财报业务 | 原 38 家加新增 61 家 A 股公司，共 28 类业务、142 条带出处的业务关系。按研究日检查披露时间和 550 天证据窗口 | [新增财报摘录](../../data/market_disclosures.json) |
| 股价 | 新增 61 家共 28,691 条历史收盘价，60 条序列为前复权，688107.SH 为普通日线。另对 102 只证券做收盘价和涨跌幅复核 | [历史日线](../../data/market_prices_history.json) · [核验结果](../../data/market_check.json) |
| 主力净额 | 原 38 只保留 60 日。扩展 99 只在 11 月 16 日至 12 月 11 日有 1,980 条逐日观测，28 个业务均可查 1、5、10、20 日 | [补充日线](../../data/main_supplement.json) |
| 融资净买入 | 沪深北 3,899 个代码，60 个共同披露日截至 12 月 10 日。按融资买入减偿还计算，单位人民币 | [资金历史](../../data/capital_history.json) |
| 港股通 | 672 个代码有持仓变动估值，60 期截至 12 月 11 日。活跃榜交易净买入只覆盖 56 个代码 | [资金快照](../../data/capital_snapshot.json) · [计算逻辑](../../code/capital.py) |

主力净额采用大单和超大单分档，无法确认交易者身份。港股通持仓变动乘收盘价得到港元估值，受结算和公司行动影响，不能代替成交净买入。各类资金分开统计，缺值留空。跨板块汇总需先对成分去重。

## 3. 图谱如何表达关系

[完整市场图谱](../../code/market_graph.py) 含 **6,067 个节点、6,985 条边、2,055 条来源记录**。8 类节点包括公司 982、其他组织 4,235、业务 28、证券 102、收益 102、个股资金 396、板块资金 112 和事件 110。17 类边中，业务披露、证券上市、资金观测和供需关系分别表达。事件包括 99 条财报、9 条技术和 2 条政策记录，观察窗口未走完时保留空值。

- 沿 `DISCLOSES_BUSINESS` 从业务反查公司，通过 `source_ids` 查财报原页。沿 `LISTED_AS` 找到证券，再访问 `HAS_RETURN` 和 `HAS_FLOW`。共享业务意味着成分重合，无法据此推导供需关系或资金转移。
- [产业链证据](../../data/chain_evidence.json) 来自 702 个披露主体的 777 份文件，连接 950 个 A 股代码、28 个港股代码及 4,235 个企业、品牌或机构，共 5,213 个主体。[另有 69 个港股代码](../../data/chain_cross_listings.json)可按发行人全称唯一匹配后反查，不重复计数。
- 5,404 条直连关系中，5,297 条 `SUPPLIES` 从供应方指向客户，可查询两跳路径。其余 107 条区分中标、入围、采用、验证、合作、同行与竞争。两跳路径仅表示两条披露关系相连，不能证明同一订单或利润传导。

### 核对英威腾的供应商和客户

英威腾（002334.SZ）历史供需有 4 家上游、1 家下游。[年报第 199 页](https://static.cninfo.com.cn/finalpage/2026-03-31/1225061248.PDF#page=199)可查向深圳市凯琦佳科技股份有限公司采购的记录。[半年报第 165 页](https://static.cninfo.com.cn/finalpage/2026-08-28/1225520244.PDF#page=165)可查向苏州新联电机采购和向常州市步云工控自动化股份有限公司销售的记录。中标单独展示。

![英威腾的上游供应商、下游客户及披露证据](invt.png)

[逐家公司核对](coverage.md)可见，全历史下 99 家都有双向供需记录。筛选 **2025 年 1 月 1 日起披露** 的文件后，44 家两侧都有，10 家仅有上游，27 家仅有下游，18 家两侧待补。披露年份可能晚于实际交易年份。历史关系无法证明当前仍在供货。

本轮从 509 条增加至 5,404 条，新增 230 条按原文选取，另有 2,005 条来自前五名表、2,660 条来自关联交易表。[表格提取程序](../../code/chain_tables.py)读取 `pdftotext -layout` 结果，保留原页、摘录和文件哈希等信息。引用金额时请检查交易方向、比较期、单位和合并范围。匿名编号、方向不明或零金额的记录不自动补全。同向同类关系保留代表证据，不能据此汇总历年交易金额。

### 如何看置信度

| 关系来源 | 置信度 | 归档条数 |
| --- | --- | ---: |
| 前五名表和关联交易表自动提取 | 低（`low`） | 4,665 |
| 从原文选取，含早期收录的关系 | 普通（`standard`） | 739 |

等级只反映关系的提取方式，不能换算为统计概率，也无法说明交易当前是否持续。网页默认显示全部关系。选择“隐藏低置信度”后，供需双方、样本覆盖数和路径数量一起重算。点击交易方仍可查看原文、披露日期及 PDF 原页。

图谱导出的产业链边和 GraphMCP 的 `direct`、`paths` 都带有 `confidence` 字段。两跳路径中任一段为低置信度，整条路径就标为低。以科华数据为例，隐藏低置信度关系后，直连仍有 40 条，两跳路径从 267 条变为 262 条。过滤发生在分页之前。可在 MCP 客户端的 `tools/call` 中使用以下参数。

```json
{"name":"industry_chain","arguments":{"symbol":"002335.SZ","include_low_confidence":false}}
```

[查看神州数码的低置信度标签和原表证据](confidence.png)

<details>
<summary>展开查看科华数据的 13 家上游、17 家下游及两跳路径</summary>

![科华数据的产业链及证据明细](kehua.png)

科华数据（002335.SZ）有 40 条直连关系和 267 条两跳路径。可从[新能股份年报第 16 页](https://static.cninfo.com.cn/finalpage/2026-04-18/1225123520.PDF#page=16)核对交易对方披露的采购记录。

</details>

## 4. GraphMCP 接口与网页联调

在 MCP 客户端中把工作目录设为仓库根目录，选择已安装依赖的 Python 解释器，以 stdio 方式运行下列命令。固定日期便于复现历史结果。

```bash
python code/mcp_server.py --as-of 2026-12-11
```

下表给出[服务端](../../code/mcp_server.py)的 12 个市场工具和参数示例。在客户端选工具，再传入对应参数。只有最新报价需要另开允许联网的当日会话。

| 调用示例 | 返回内容和适用范围 |
| --- | --- |
| `market_directory(query="00700")` | 搜索名录、行情和行业。也可传 `symbols=["002335.SZ","00700.HK"]` |
| `market_quote(symbol="00700.HK", provider="tencent")` | 联网查单只证券最近报价，历史研究禁用 |
| `business_market_graph(category="ups")` | 业务、公司、两地证券、收益、资金和来源组成的子图 |
| `industry_chain(symbol="英威腾", depth=2, since="2025-01-01", path_offset=0, path_limit=100)` | 返回供需双方、直连证据、两跳路径和覆盖情况。省略 `since` 查看全部历史 |
| `sector_connections(category="ups", window=5)` | 扩展池的共同成分、业务出处、逐股和逐日贡献 |
| `market_events(symbol="002335.SZ")` | 事件依据及已经走完的观察窗口，可按 `kind` 筛选 |
| `capital_rotation(metric="main", category="biz:ups", window=20)` | 分口径查询主力、融资和港股通估值。后两项用 `margin`、`south` |
| `sector_fund_flow(window=5)` | 原 38 股研究池的业务资金排名和逐股净额 |
| `sector_rotation(category="晶圆代工")` | 原池 20 日涨跌、上涨家数及五日前排名 |
| `sector_timing(category="ups", pool="expanded", limit=20)` | 扩展池资金与后续收益的关系。省略 `pool` 默认原池 |
| `cross_listing_returns()` | 原有三对 A/H 样本在共同交易日的本币收益 |
| `rotation_replay(year=2025, period=1, cost_bps=10)` | 首期成分和交易结果。`period=0` 查看全年摘要，`quote_gaps` 列示缺价原因 |

[产业链查询](../../code/industry_study.py)支持公司名、证券代码和 `org:机构全名`。输入 `00763.HK` 可映射至 `000063.SZ`，返回 `matched_hk_listing`。查看 `path_total` 获取总数。若 `next_path_offset` 非空，将其作为下一次的 `path_offset`，每页最多 500 条。

### 验收示例 · UPS 净流出是否普遍

向 MCP 的 `tools/call` 传入以下参数。

```json
{"name":"sector_connections","arguments":{"category":"ups","window":5}}
```

12 月 7 日至 11 日，`flow.covered` 应为 4。`flow.net_cny` 为 −105,026,891 元，`flow.by_symbol_cny` 中科华数据为 −111,085,003 元。其余三家合计 **净流入 6,058,112 元**。所以板块合计净流出，板块内的公司方向有分歧。将 `window` 改为 20，四家合计为 −349,360,778 元。

![UPS 板块资金拆解与成分股贡献](ups.png)

扩展池内有 24 个业务达到至少 3 只成分的门槛。共同窗口仅 20 个交易日，当日、次日和随后 5 日最多有 20、19 和 15 组观测。后五日窗口重叠，相关系数不能说明资金流导致后续涨跌。

[本机 HTTP 服务](../../code/app.py)通过 `GET /api/market-explorer` 提供快照和图谱，通过同源 `POST /api/market-quote?symbol=002335.SZ&provider=tencent` 单独查价。[自选页](../../site/watchlist.js)支持腾讯报价按需查询或每 60 秒刷新。可选 iFinD 需设置 `IFIND_ACCESS_TOKEN`，可能消耗授权额度，尚未用付费账号联调。历史研究或 `FINGRAPH_OFFLINE=1` 禁止联网查价。

## 5. 两个答辩问题

**图谱相对 Codex 或 RAG 的优势在哪里？** 图谱把公司身份、披露时点、业务关系和原页固定下来，Codex 或检索系统可以调用同一套接口做跨公司去重、路径追溯和资金加总。上面的 UPS 拆分能逐股核算，也能回查每只股票入选的财报依据。

[原项目的 9 道同业财务题](../../data/final_benchmark/PEER_FINANCIAL.md)中，图谱首轮答对 7 题，BM25 加核表答对 8 题。在双方共同答对的 7 题中，图谱核查 65 页，另一条路线核查 118 页。这个实验支持在该组题上减少查页工作，未直接比较 Codex，也不能证明图谱普遍更准。

**这个系统能直接用来赚钱吗？** 已有可复现的盈利和亏损案例，尚无实盘验证。原 38 股池按当时可见的财报分组，选近 20 日等权涨幅最强的合格业务组，次日收盘进入，每 5 个交易日换仓。对照组取同池同数量的强势个股。两段独立起算，单边成本 10 个基点。

| 历史模拟区间 | 期数 | 业务轮动净收益 | 个股动量净收益 | 轮动最大回撤（按期末计算） |
| --- | ---: | ---: | ---: | ---: |
| 2025-02-10 至 2025-12-30 | 44 | +99.92% | +74.71% | 36.63% |
| 2026-01-06 至 2026-12-10 | 45 | −12.68% | −8.03% | 57.82% |

单边成本提高到 30 个基点后，轮动结果降至 +67.66% 和 −27.07%。2025 年另一个等权基准有 7 期[停牌缺价](../../data/replay_halts.json)，全年收益留空。回放存在事后选样偏差，未模拟整手、涨跌停和冲击成本，期内回撤可能更大。新增产业链和资金数据没有进入交易信号，不能把这段收益归功于它们。

## 6. 日更、导出与测试

**个人分支仅做只读采集测试，云端定时发布尚未启用。** [已有 Actions 运行记录](https://github.com/6Youngior/knowledgeGraph/actions/runs/49054564766)中 `collect` 成功，`publish` 按设计跳过。[工作流](../../.github/workflows/market-daily.yml)的个人分支推送仅在指定脚本或工作流变动时触发，普通文档更新不会启动采集。

- 本地可运行 `python code/refresh_capital.py`，或设置 `FINGRAPH_DAILY=1` 启动服务。北京时间 08:45、18:30 检查更新，各来源校验通过后写入 `data/daily/`。失败项保留前值，页面日期以各来源为准。
- 团队将来若决定启用云端定时发布，需先核实行情再分发权限并将工作流合入默认分支。只有 `main` 上的定时或手动任务能发布到 `zhang-l-i-n-market-daily`。首次成功发布后，可用 `FINGRAPH_DAILY=cloud` 每 30 分钟同步。详见[部署与回退](../MarketWatch.md)。
- 日更只处理支持的行情和资金数据。新股、财报、事件与产业链关系需要另行补录。静态网页和历史回放保持原有快照。

在根目录导出图谱和回放，随后进入 `code` 目录运行本次核对的 7 个测试模块。功能提交 `e303507` 本地通过 51 项测试。

```bash
python -X utf8 code/market_graph.py > market_graph.json
python -X utf8 code/rotation.py > rotation_replay.json
cd code
python -B -m unittest test_capital test_cloud_capital test_industry_study test_market_catalog test_mcp test_showcase test_market_analytics
```
