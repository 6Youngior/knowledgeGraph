# 市场图谱与自选

启动项目后打开首页「市场与自选」或 /watchlist。搜索证券简称、完整代码、市场、行业或业务，点星号分别收藏股票和板块。板块收藏只记录板块 ID。用户可将浏览器本地列表导出为 JSON，在另一浏览器中合并导入。不同域名、端口和离线页面各用独立存储。

## 看盘和证据

- 行情和板块平均值是 2026-12-11 的本币快照。板块取样本当日涨跌幅等权平均，剔除停牌，按证券代码计数。行业分类来自行情商。业务标签必须有财报原文、披露日期和页码，不能当成供应关系或同花顺概念成分。
- 点公司名，A 股可跳同花顺行情、概念题材和资金流向，港股可跳行情及公司动态。第三方网页可能要求登录或限制访问，个别证券未必有对应栏目。不会同步第三方自选、账号或私有数据。
- 本机服务页的「查最新价」只发送选中代码到所选行情源。默认腾讯，可勾选每 60 秒刷新。页面隐藏时暂停请求，换股、切源或失败会停止自动刷新。休市返回最近报价，行情可能延迟。此区域独立于图谱快照和历史回测。
- 可选同花顺 [iFinD 数据接口](https://ftwc.51ifind.com/gwstatic/static/ds_web/quantapi-web/help-center/manual.html)。将有行情权限的 IFIND_ACCESS_TOKEN 写入本机 .env 并重启，或由 MCP 启动环境注入。只调用 real_time_quotation 的 latest，按授权计费或消耗额度，过期需更新。没有凭据时明确提示，不会擅自切换来源。尚未用付费账户联调。FINGRAPH_OFFLINE=1 或研究日期早于今天时禁止联网。
- 资金流仍为 38 只 A 股的东方财富历史主力净额，没有将同花顺盘中资金流或概念成分复制为图谱事实。

## 数据边界与复核

1. data/market_directory.json 按代码去重，含 5,582 个沪深北 A 股代码、1 个沪市存托凭证及 2,805 个香港股本证券代码（含不同货币柜台、投资公司和预托证券）。不含 ETF、权证、债券、港交所非上市可交易证券。非发行人计数，非持续更新的上市清单。
2. [巨潮证券目录](https://www.cninfo.com.cn/new/data/szse_stock.json)与东方财富 2026 三季报 RPT_LICO_FN_CPD 股票代码并集，取 00、30、60、68、92 段，北交所使用新代码。行业用 PUBLISHNAME，奥精医疗、森峰激光未分类。香港采用[港交所证券表](https://www.hkex.com.hk/chi/services/trading/securities/securitieslists/ListOfSecurities_c.xlsx)股本分类，并关联东方财富 RPT_HKF10_INFO_ORGPROFILE 的 BELONG_INDUSTRY。港交所文件表头标记 12 月 14 日，仅用于候选名录，按上市日和 12 月 11 日实际报价过滤。两地仅纳入腾讯当日有效或停牌记录，未上市、已退市或无报价不补造。新股、代码调整和供应商缺漏可能造成偏差。
3. data/market_disclosures.json 为 61 家新增公司 2026 半年报的 76 条业务摘录。链接按 PDF 物理页定位，保留原文件 SHA256，摘录去空白。通过 market_catalog.expanded_graph 叠加为 99 家公司、28 类业务和 142 条有出处的业务边。原 38 家的冻结预测、轮动和实验证据不变。
4. data/market_check.json 对 99 只 A 股及平安银行、贵州茅台、纬达光电核验当日收盘和前一日收盘计算的涨跌幅，102 只两项均一致。无除权调整的相邻收盘比不一定等同于交易所涨跌幅。另用同花顺 01 前复权序列算 99 只样本 11 月 13 日至 12 月 11 日的 20 日涨跌。可运行 python code/check_market_prices.py 核对，默认不写盘，需外网且日线滚动窗口过期后不可重取。详见各行 url 和 qfq_url。原研究池的历史轮动沿用腾讯原快照，口径可能不同。

## GraphMCP

- market_directory(query="00700") 支持五位港股、六位 A 股精确查询。market_directory(market="HK", industry="半导体", limit=10) 分页查行业，返回 CLASSIFIED_IN 关系及外链。symbols 可传 1–100 个自选代码。浏览器私有自选不会自动提供给 MCP。
- business_market_graph(category="ups") 查财报子图。新关系按披露日生效，资金流不可用时 missing 会说明。
- market_quote(symbol="00700.HK", provider="tencent") 主动联网查最新一笔。可选 ifind，需授权。市场和价格时效以行情源为准。
- GET /api/market-explorer 返回本地快照和证据图。POST /api/market-quote?symbol=002335.SZ&provider=tencent 仅本机同源调用。所有演示数据限于研究，另行发布数据前需确认授权。

## 板块关联与资金流向

- 入口 /watchlist?tab=relations&sector=server。选择右侧业务查看共同成分，点公司复核两侧的财报页。业务对以去重后的共同发行人连接，每对仅一条无向 SHARES_ISSUERS，记录共同证券、并集大小和双方原页。其他行业或交易板块可通过页面按名录成分匹配到财报业务。
- 入口 /watchlist?tab=flows&sector=ai-server。可切换 1、5、20 个交易日，点「比较各业务板块」查其他分组。净额仅汇总窗口内每日都有东方财富记录的股票，资金时间窗不足时不填零。逐股指标由 HAS_FLOW 连接，INCLUDED_IN 指向板块汇总观测，HAS_SECTOR_FLOW 将业务连接到观测。跨组加总会重复计数。指标正负不能证明板块间有直接资金往来。
- GraphMCP 调用 sector_connections(category="服务器", window=5, as_of="2026-12-11")。返回共同公司、引文索引、原页、窗口内逐股和逐日净额。flow 为空表示无覆盖。该工具使用扩展财报池，原 sector_fund_flow 仍使用冻结的 38 股池。

## 产业链、板块轮动和事件驱动

- 打开 /watchlist?tab=chain&symbol=688262.SH 或调用 `industry_chain(symbol="国芯科技", depth=2)`。从 data/chain_evidence.json 读取半年报及募集说明书中点名的公司关系，保留披露方、日期和 PDF 原页。SUPPLIES 从供应方指向客户，仅此类关系参与两跳查询。COMPETES_WITH 和 PEER 分别表示点名竞争对手与同行，保留原披露方。QUALIFIED 表示采购入围，ADOPTED_BY 表示采用方案。公司名按对应发行人或集团归集。历史披露不能证明当前合同仍在执行，更不能推断同一订单或利润沿路径传导。
- 打开 /watchlist?tab=timing&sector=ai-server 或调用 `sector_timing(category="AI 服务器", limit=60)`。在 38 股研究池内按当时已披露的业务分组，至少 3 只且当天主力净额齐全才纳入。比较每日净额总和与当日、次日、随后 5 日成分股等权涨跌的 Pearson 相关系数，并按净额正负分组统计。领跑板块按净流入家数占比排名，保留并列。缺价不补。五日窗口重叠，收盘信号并不保证可按当日收盘价成交。
- 打开 /watchlist?tab=events&symbol=002335.SZ 或调用 `market_events(kind="政策")`。每家公司保留截至查询日有业务证据的最近一份财报。政策按公开日可用的业务关系映射企业，技术事件记录披露或参与主体。按公开日之后第一个交易日的收盘价到此后第 5 个交易日收盘价计算涨跌，用 data/event_prices.json 的同花顺前复权历史快照，早期缺少覆盖时使用腾讯研究池。同期对照为相同来源、两端有价格的样本等权表现，包含关联公司，存在事后选样偏差。该对照用于描述行情，不识别政策受益者或因果效果。
- 以上三个 GraphMCP 工具均接受 as_of（如 "2026-09-21"）。观察窗口未结束时返回空值。完整市场图谱包含产业链和事件边，按单个业务筛选的子图保持原范围。港股名录自选与历史资金流研究的覆盖范围不同。

## 收盘资金与日更

2026-12-11 起，页面的资金面板从原 38 股档案独立出来。下列口径不能混加。

| 口径 | 归档范围 | 计算与来源 |
| --- | --- | --- |
| 主力净额 | 财报池 99 只股票，1、5、10 日 | [东方财富资金流向](https://data.eastmoney.com/zjlx/detail.html)，分别取 f62、f164、f174，人民币。38 只旧样本逐日加总核对。20 日与逐日图仍按可用历史窗口，资料不全时只统计完整成分。 |
| 沪深北融资净买入 | 60 个共同披露日，2026-09-10 至 12-10 | [两融明细](https://data.eastmoney.com/rzrq/detail/0.html) RPTA_WEB_RZRQ_GGMX，逐行核对 RZMRE 减 RZCHE 等于 RZJME。12-11 只有沪市，保留单股提示，不加入跨市场数据。 |
| 港股通持股变动估值 | 60 期，2026-09-10 至 12-11 | [东方财富港股通](https://data.eastmoney.com/hsgtcg/StockStatistics.aspx) RPT_MUTUAL_STOCK_HOLDRANKS，按 RN=1 去重。修正后持股变动乘收盘价，单位港元，含结算及公司行动影响。 |
| 港股通活跃榜 | 沪、深通道各自上榜记录 | RPT_MUTUAL_TOP10DEAL 的 NET_BUY_AMT，逐项核对买入减卖出。未上榜留空，不推算全市场成交。 |
| 多周期强弱 | 当前 A 股、港股名录中有效记录 | 腾讯行情按当日、5、10、20、60 日区间涨跌等权平均。A 股字段 32/63/69/70/71，港股 32/62/66/67/68，与已有复权样本抽检。新股可能仅有上市后区间。 |

data/main_supplement.json 是固定示例窗口的补充日线，保留各证券原址。证券之星来源取超大单与大单相加并与东方财富区间数值比对，分项取整会有小额差异。数据源的交易分档不能识别交易者身份。data/capital_history.json 中 margin、south 的 series 与 days 严格对齐，每项为 [金额, 当期涨跌百分数] 或 null。data/capital_snapshot.json 含主力区间值与腾讯多周期快照。

轮动页的融资与港股通研究回看当前分组，每日最少 3 个有净额与涨跌的样本，后续表现按当期成分的逐股涨跌复合后等权平均。出现缺值时该观察留空。融资数据有披露时滞。同日相关、下期相关与前五期对比均为回顾性描述，不能作可成交回测。两组五期排名对比使用十期均完整的同一批证券。市场分组、历史价格与成交日历存在偏差。

GraphMCP 可用 `capital_rotation(metric="margin", category="biz:ups", window=5)` 查询方向与同期对比。可指定 main、margin、south，行业使用 A:银行Ⅱ 或 HK:软件服务 等键。留空返回按净额排序的有覆盖分组，分组可能重叠。用 `market_directory(symbols=["002335.SZ","00700.HK"])` 查单股口径、分期净额、行情日期及港股通上榜资料。原有 sector_timing、sector_fund_flow、sector_rotation、business_market_graph 保留历史研究截止日，用于复现。

### 日常运行

使用项目的 Python 环境执行以下命令。

```sh
python code/refresh_capital.py
python code/refresh_capital.py --only margin
FINGRAPH_DAILY=1 python code/app.py
```

第一条单次检查全部来源，第二条只更新融资（另可指定 main、prices、south、active）。第三条随网页服务启用自动检查，或独立执行 `python code/refresh_capital.py --watch`。只运行一份更新进程。北京时间 08:45 复查上一交易日的延迟披露，18:30 检查当日收盘，轮询间隔 5 分钟。启动或唤醒后补查最近已到时间点。服务关闭期间不会运行。FINGRAPH_OFFLINE=1 或设置 FINGRAPH_AS_OF 时禁用联网更新。

在「资金数据覆盖与更新时间」中查看各项日期及更新状态，更新后刷新网页。日更写入本机 data/daily，按来源校验和原子替换，不提交、不修改原始快照。融资与南向估值按日期补缺并滚动保留 60 期，任一交易所记录少于上期 95% 时暂停该窗口并稍后重查。95% 是防止缺页的阈值，无法保证每只股票都有数据。主力按原研究代码全批校验，成功后将当日区间快照另存 daily/orders。主力与腾讯行情只取最新快照，无法补齐停机期间错过的逐日记录。股价按 A、港两地分别核对收盘日，覆盖不足或来源失败时保留前值。该功能不自动纳入新上市证券、新财报、产业链关系或新事件。静态 HTML 和冻结回测不联网更新。

### GitHub Actions 迁移与分支测试

工作流模板位于 `ops/market-daily.yml`。GitHub 仅识别 `.github/workflows/market-daily.yml`。提交到个人分支后，首次添加该工作流文件或修改相关采集代码的 push 只执行 collect，测试产物保留 7 天。collect 只需 contents: read。测试不创建远端数据分支，不修改 main，不要求个人令牌或 iFinD 账户。模板和生效文件若同时存在，修改时需同步两份。

[GitHub 的定时触发规则](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)要求工作流位于默认分支。只有在团队批准合入 main 后，定时和手动调用才会进入 publish。计划按 UTC 00:45 和 10:30 执行，对应北京时间 08:45、18:30，实际时间会受 GitHub 排队影响。公开仓库长期无活动可能暂停定时任务。标准 Ubuntu runner 使用系统 Python、Git 和 curl，无需本机开机。

发布作业单独申请 contents: write。远端仅写 zhang-l-i-n-market-daily，首次生成独立根提交。market.json 含独立的行情和历史快照以及各来源状态，orders 仅记录成功获取的主力区间。该仓库为公开仓库，发布前应确认行情数据的再分发权限。不得放入任何自选、私有配置或密钥。工作流只从旧分支提取 JSON，校验时间、样本和数据结构。遇到单项失败保留该项旧值并发出警告，全部失败或旧任务试图覆盖较新版本时停止发布。采集和发布之间的交接使用本次运行产物。

首次发布确认成功后，再将网页服务的 FINGRAPH_DAILY 从 1 改为 cloud，并重启。服务启动时及其后每 30 分钟从 GitHub 同步，失败后 10 分钟重试。数据先校验后原子写入 data/daily/github.json。可单独运行 `python code/cloud_capital.py` 手动拉取。回退时把 FINGRAPH_DAILY 改回 1 并重启，恢复本机旧缓存和原定时采集。固定历史日期及离线模式均不自动联网。仅在个人分支准备期间继续用本机日更。

本地测试命令如下，在仓库根目录执行，测试目录无需提交。

```sh
(cd code && python -B -m unittest test_capital test_cloud_capital)
actionlint ops/market-daily.yml
bash -n ops/market-state.sh
python -B code/cloud_capital.py --publish /tmp/market-daily-local-test
```
