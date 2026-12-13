# 市场图谱与自选

启动项目后打开首页「市场与自选」或 /watchlist。搜索证券简称、完整代码、市场、行业或业务，点星号分别收藏股票和板块。板块收藏只记录板块 ID。用户可将浏览器本地列表导出为 JSON，在另一浏览器中合并导入。不同域名、端口和离线页面各用独立存储。

## 看盘和证据

- 行情和板块平均值是 2026-12-11 的本币快照。板块取样本当日涨跌幅等权平均，剔除停牌，按证券代码计数。行业分类来自行情商。业务标签必须有财报原文、披露日期和页码，不能当成供应关系或同花顺概念成分。
- 点公司名，A 股可跳同花顺行情、概念题材和资金流向，港股可跳行情及公司动态。第三方网页可能要求登录或限制访问，个别证券未必有对应栏目。不会同步第三方自选、账号或私有数据。
- 本机服务页的「查最新价」只发送选中代码到所选行情源。默认腾讯，可勾选每 60 秒刷新。页面隐藏时暂停请求，换股、切源或失败会停止自动刷新。休市返回最近报价，行情可能延迟。此区域独立于图谱快照和历史回测。
- 可选同花顺 [iFinD 数据接口](https://ftwc.51ifind.com/gwstatic/static/ds_web/quantapi-web/help-center/manual.html)。将有行情权限的 IFIND_ACCESS_TOKEN 写入本机 .env 并重启，或由 MCP 启动环境注入。只调用 real_time_quotation 的 latest，按授权计费或消耗额度，过期需更新。没有凭据时明确提示，不会擅自切换来源。尚未用付费账户联调。FINGRAPH_OFFLINE=1 或研究日期早于今天时禁止联网。
- 扩展财报池含 99 只 A 股最近 20 个交易日的主力净额，原 38 股保留 60 日研究窗口，没有将同花顺盘中资金流或概念成分复制为图谱事实。

## 数据边界与复核

1. data/market_directory.json 按代码去重，含 5,582 个沪深北 A 股代码、1 个沪市存托凭证及 2,805 个香港股本证券代码（含不同货币柜台、投资公司和预托证券）。不含 ETF、权证、债券、港交所非上市可交易证券。非发行人计数，非持续更新的上市清单。
2. [巨潮证券目录](https://www.cninfo.com.cn/new/data/szse_stock.json)与东方财富 2026 三季报 RPT_LICO_FN_CPD 股票代码并集，取 00、30、60、68、92 段，北交所使用新代码。行业用 PUBLISHNAME，三季报未返回行业的奥精医疗和森峰激光沿用 2026 半年报同字段（医疗器械、自动化设备），来源和报告期记录在名录内。香港采用[港交所证券表](https://www.hkex.com.hk/chi/services/trading/securities/securitieslists/ListOfSecurities_c.xlsx)股本分类，并关联东方财富 RPT_HKF10_INFO_ORGPROFILE 的 BELONG_INDUSTRY。港交所文件表头标记 12 月 14 日，仅用于候选名录，按上市日和 12 月 11 日实际报价过滤。两地仅纳入腾讯当日有效或停牌记录，未上市、已退市或无报价不补造。新股、代码调整和供应商缺漏可能造成偏差。
3. data/market_disclosures.json 为 61 家新增公司 2026 半年报的 76 条业务摘录。链接按 PDF 物理页定位，保留原文件 SHA256，摘录去空白。通过 market_catalog.expanded_graph 叠加为 99 家公司、28 类业务和 142 条有出处的业务边。原 38 家的冻结预测、轮动和实验证据不变。
4. data/market_check.json 对 99 只 A 股及平安银行、贵州茅台、纬达光电核验当日收盘和前一日收盘计算的涨跌幅，102 只两项均一致。无除权调整的相邻收盘比不一定等同于交易所涨跌幅。另用同花顺 01 前复权序列算 99 只样本 11 月 13 日至 12 月 11 日的 20 日涨跌。可运行 python code/check_market_prices.py 核对，默认不写盘，需外网且日线滚动窗口过期后不可重取。详见各行 url 和 qfq_url。原研究池的历史轮动沿用腾讯原快照，口径可能不同。

## GraphMCP

- market_directory(query="00700") 支持五位港股、六位 A 股精确查询。market_directory(market="HK", industry="半导体", limit=10) 分页查行业，返回 CLASSIFIED_IN 关系及外链。symbols 可传 1–100 个自选代码。浏览器私有自选不会自动提供给 MCP。
- business_market_graph(category="ups") 查财报子图。新关系按披露日生效，资金流不可用时 missing 会说明。
- market_quote(symbol="00700.HK", provider="tencent") 主动联网查最新一笔。可选 ifind，需授权。市场和价格时效以行情源为准。
- GET /api/market-explorer 返回本地快照和证据图。POST /api/market-quote?symbol=002335.SZ&provider=tencent 仅本机同源调用。所有演示数据限于研究，另行发布数据前需确认授权。

## 板块关联与资金流向

- 入口 /watchlist?tab=relations&sector=server。选择右侧业务查看共同成分，点公司复核两侧的财报页。业务对以去重后的共同发行人连接，每对仅一条无向 SHARES_ISSUERS，记录共同证券、并集大小和双方原页。其他行业或交易板块可通过页面按名录成分匹配到财报业务。
- 入口 /watchlist?tab=flows&sector=ai-server。可切换 1、5、10、20 个交易日，点「比较各业务板块」查其他分组。有独立区间净额时采用原值，逐日汇总只计窗口完整的股票，资金时间窗不足时不填零。逐股指标由 HAS_FLOW 连接，INCLUDED_IN 指向板块汇总观测，HAS_SECTOR_FLOW 将业务连接到观测。跨组加总会重复计数。指标正负不能证明板块间有直接资金往来。
- GraphMCP 调用 sector_connections(category="服务器", window=5, as_of="2026-12-11")。返回共同公司、引文索引、原页、窗口内逐股和逐日净额。flow 为空表示无覆盖。该工具使用扩展财报池，原 sector_fund_flow 仍使用冻结的 38 股池。

## 产业链、板块轮动和事件驱动

- 截至 2026-12-11，自选名录包含 8,388 个证券代码。产业链由 702 个披露主体的 777 份文件支撑，5,213 个参与节点包括 950 个 A 股代码（含北交所）、28 个港股代码和 4,235 个未绑定证券代码的企业、品牌或机构。另有 69 个港股代码可通过同一发行人查询，不重复计数。股票池、财报池、图谱节点和上市公司数口径不同。
- 原 38 家研究样本和新增 61 家组成 99 家财报业务池。全历史下每家至少有一条上游和一条下游披露。按 2025 年起发布的文件筛选，44 家双向都有，10 家仅有上游，27 家仅有下游，18 家两侧均无。未收录不表示没有交易。回放成分保持原样。
- 5,404 条关系中，5,297 条 SUPPLIES 描述采购、供应、服务、渠道或终端客户，方向从供应方指向客户。剩余 107 条为中标 BID_WON、入围或定点 QUALIFIED、方案采用 ADOPTED_BY、技术验证或适配 VALIDATED_BY、合作 PARTNERS_WITH、竞争 COMPETES_WITH 和同行 PEER。仅供需参加两跳查询，不推断同单、持续供货或利润传导。
- 本轮从 509 条增加到 5,404 条。其中 230 条按原文选取，2,005 条来自前五名表，2,660 条来自关联交易表。后两类使用 `code/chain_tables.py` 在 `pdftotext -layout` 结果中筛选，对照证券全称、原文、物理页和 SHA-256，由查询层统一标记低置信度。跨行名称、匿名编号、零额或不明确的方向不自动补全。表格可能包含比较期，金额、币种、实际交易期和合并范围均以原页为准。相同方向及关系类型只留一条代表证据，不能按此还原历年交易量。
- 置信度按提取方式分档。前五名表和关联交易表自动提取的 4,665 条为 `low`，原文选取的 739 条为 `standard`。导出的产业链边、GraphMCP 直连和两跳路径均带 `confidence`。两跳取较低等级。网页默认显示全部，可选择“隐藏低置信度”，对应 `industry_chain(symbol="002335.SZ", include_low_confidence=False)`。先筛选再统计和分页，`coverage.low_confidence` 是筛选后全图低置信度关系数。等级不代表概率或当前的供货状态。
- 数据文件为 `data/chain_evidence.json` 和 `data/chain_cross_listings.json`。后者使用东方财富企业档案的公司全称，统一空白和全角字符，仅唯一对应的 A/H 发行人建立别名。港股输入解析到同一发行人，返回 matched_hk_listing。映射仅在名录快照日后可用。行情日更不会自动更新产业链证据。
- 网页打开 `/watchlist?tab=chain&symbol=002335.SZ`，输入代码或机构名称，按年份筛选披露。点击交易方查看证据和原始文件，再从证据栏跳至该交易方。两跳结果按需加载。
- GraphMCP 示例为 `industry_chain(symbol="英威腾", since="2025-01-01", as_of="2026-12-11", depth=2, path_limit=100, path_offset=0)`。返回上游 suppliers、下游 customers、所有直连证据 direct、两跳 paths、名称 names 和期间覆盖 coverage。按 path_total 查看总数，next_path_offset 非空时继续翻页，单页最多 500 条。省略 since 可查历史。可输入 `苏州新联电机有限公司`、`00763.HK` 或以 `org:` 开头的原名标识。
- 打开 /watchlist?tab=timing&sector=ai-server 或调用 `sector_timing(category="AI 服务器", limit=60)`。在 38 股研究池内按当时已披露的业务分组，至少 3 只且当天主力净额齐全才纳入。比较每日净额总和与当日、次日、随后 5 日成分股等权涨跌的 Pearson 相关系数，并按净额正负分组统计。领跑板块按净流入家数占比排名，保留并列。缺价不补。五日窗口重叠，收盘信号并不保证可按当日收盘价成交。
- 打开 /watchlist?tab=events&symbol=002335.SZ 或调用 `market_events(kind="政策")`。每家公司保留截至查询日有业务证据的最近一份财报。政策按公开日可用的业务关系映射企业，技术事件记录披露或参与主体。按公开日之后第一个交易日的收盘价到此后第 5 个交易日收盘价计算涨跌，用 data/event_prices.json 的同花顺前复权历史快照，早期缺少覆盖时使用腾讯研究池。同期对照为相同来源、两端有价格的样本等权表现，包含关联公司，存在事后选样偏差。该对照用于描述行情，不识别政策受益者或因果效果。
- 以上三个 GraphMCP 工具均接受 as_of（如 "2026-09-21"）。观察窗口未结束时返回空值。完整市场图谱包含产业链和事件边，按单个业务筛选的子图保持原范围。港股名录自选与历史资金流研究的覆盖范围不同。

## 收盘资金与日更

2026-12-11 起，页面的资金面板从原 38 股档案独立出来。下列口径不能混加。

| 口径 | 归档范围 | 计算与来源 |
| --- | --- | --- |
| 主力净额 | 财报池 99 只股票，1、5、10 日及固定 20 日 | [东方财富资金流向](https://data.eastmoney.com/zjlx/detail.html)，分别取 f62、f164、f174，人民币。38 只旧样本逐日加总核对。20 日与逐日图仍按可用历史窗口，资料不全时只统计完整成分。 |
| 沪深北融资净买入 | 60 个共同披露日，2026-09-10 至 12-10 | [两融明细](https://data.eastmoney.com/rzrq/detail/0.html) RPTA_WEB_RZRQ_GGMX，逐行核对 RZMRE 减 RZCHE 等于 RZJME。12-11 只有沪市，保留单股提示，不加入跨市场数据。 |
| 港股通持股变动估值 | 60 期，2026-09-10 至 12-11 | [东方财富港股通](https://data.eastmoney.com/hsgtcg/StockStatistics.aspx) RPT_MUTUAL_STOCK_HOLDRANKS，按 RN=1 去重。修正后持股变动乘收盘价，单位港元，含结算及公司行动影响。 |
| 港股通活跃榜 | 沪、深通道各自上榜记录 | RPT_MUTUAL_TOP10DEAL 的 NET_BUY_AMT，逐项核对买入减卖出。未上榜留空，不推算全市场成交。 |
| 多周期强弱 | 当前 A 股、港股名录中有效记录 | 腾讯行情按当日、5、10、20、60 日区间涨跌等权平均。A 股字段 32/63/69/70/71，港股 32/62/66/67/68，与已有复权样本抽检。新股可能仅有上市后区间。 |

data/main_supplement.json 是固定示例窗口的补充日线，保留各证券原址。新增的英威腾保留东方财富日线。其余 60 只使用准上市的东财口径历史图表（QD_CHARTS.flow.data，以亿元为单位，换算成人民币元后精度为百元）。逐股核对日期及 1、5、10 日加总与东方财富区间值，最大绝对差分别为 49、147、206 元，均在每条 50 元取整容差内。数据源的交易分档不能识别交易者身份。data/capital_history.json 中 margin、south 的 series 与 days 严格对齐，每项为 [金额, 当期涨跌百分数] 或 null。data/capital_snapshot.json 含主力区间值与腾讯多周期快照。

轮动页的融资与港股通研究回看当前分组，每日最少 3 个有净额与涨跌的样本，后续表现按当期成分的逐股涨跌复合后等权平均。出现缺值时该观察留空。融资数据有披露时滞。同日相关、下期相关与前五期对比均为回顾性描述，不能作可成交回测。两组五期排名对比使用十期均完整的同一批证券。市场分组、历史价格与成交日历存在偏差。

GraphMCP 可用 `capital_rotation(metric="margin", category="biz:ups", window=5)` 查询方向与同期对比。可指定 main、margin、south，行业使用 A:银行Ⅱ 或 HK:软件服务 等键。留空返回按净额排序的有覆盖分组，分组可能重叠。用 `market_directory(symbols=["002335.SZ","00700.HK"])` 查单股口径、分期净额、行情日期及港股通上榜资料。原有 sector_timing、sector_fund_flow、sector_rotation、business_market_graph 保留历史研究截止日，用于复现。

### 固定历史窗口的复核方法

以 2026-12-11 为截止日，11 月 16 日至 12 月 11 日有 99 × 20 = 1,980 条主力观测。1、5、10、20 日的 28 个业务均覆盖全部成分。股票可跨业务出现，请勿把各业务加总。查询更早的历史日时，只计算有足够记录的成分。20 日数据与日更独立，最新窗口有变化时按各自日期比较。

- 网页可从 /watchlist?tab=flows&sector=ups 选择 20 日查看 4 只成分，或通过 /watchlist?tab=timing&sector=ups&pool=expanded 查看扩展样本。主力研究可切换扩展 99 股或原 38 股。扩展样本中 24 个业务满足至少 3 只成分的门槛。同日、次日和随后 5 日最多有 20、19 和 15 组观测。
- 在 GraphMCP 中用 `sector_connections(category="ups",window=20)` 或 `capital_rotation(metric="main",category="biz:ups",window=20)` 可以核对同一截止日的净额。用 `sector_timing(category="ups",pool="expanded",limit=20)` 查询扩展时序。接口未传 pool 时沿用原 38 股研究。
- data/market_prices_history.json 单独保存新增 61 家公司的 28,691 条腾讯历史收盘价。60 条序列为前复权，688107.SH 使用普通日线。原始网址和字段随记录保存。按查询日裁剪后用于历史业务图和扩展轮动，不进入原交易回放。
- data/replay_halts.json 记录 6 家公司的复牌公告。2025 年同池等权有 7 个持有期缺成交价，涉及 10 条进出场记录。rotation_replay 的 quote_gaps 字段按期号、代码和进出场日期给出原因，查询截止日早于复牌公告时不提前引用。保留缺失收益。
- 8,388 个名录代码中 114 个处于停牌状态，另 5 个港股代码在腾讯历史接口只有 0 或 1 根日线。保持多周期涨跌为空。融资、南向及活跃榜仅保留披露范围，跨市场窗口不使用部分到齐的最新交易日。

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

工作流以 `ops/market-daily.yml` 模板保留，主分支本次不安装自动任务，不会自动联网采集或发布。需要启用时，由维护者审核数据来源和写入权限后安装到 `.github/workflows/market-daily.yml`，并显式设置仓库变量 `FINGRAPH_MARKET_DAILY_ENABLED=1`。未启用时可手动做 collect 验证，不发布数据；collect 只需 contents: read。

[GitHub 的定时触发规则](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)要求工作流位于默认分支。仅当维护者安装工作流并启用上述变量后，默认分支的定时或手动调用才会进入 publish。计划按 UTC 00:45 和 10:30 执行，对应北京时间 08:45、18:30，实际时间会受 GitHub 排队影响。公开仓库长期无活动可能暂停定时任务。标准 Ubuntu runner 使用系统 Python、Git 和 curl，无需本机开机。

发布作业单独申请 contents: write。远端仅写 zhang-l-i-n-market-daily，首次生成独立根提交。market.json 含独立的行情和历史快照以及各来源状态，orders 仅记录成功获取的主力区间。该仓库为公开仓库，发布前应确认行情数据的再分发权限。不得放入任何自选、私有配置或密钥。工作流只从旧分支提取 JSON，校验时间、样本和数据结构。遇到单项失败保留该项旧值并发出警告，全部失败或旧任务试图覆盖较新版本时停止发布。采集和发布之间的交接使用本次运行产物。

首次发布确认成功后，再将网页服务的 FINGRAPH_DAILY 从 1 改为 cloud，并重启。服务启动时及其后每 30 分钟从 GitHub 同步，失败后 10 分钟重试。数据先校验后原子写入 data/daily/github.json。可单独运行 `python code/cloud_capital.py` 手动拉取。回退时把 FINGRAPH_DAILY 改回 1 并重启，恢复本机旧缓存和原定时采集。固定历史日期及离线模式均不自动联网。仅在个人分支准备期间继续用本机日更。

本地测试命令如下，在仓库根目录执行，测试目录无需提交。

```sh
(cd code && python -B -m unittest test_capital test_cloud_capital)
actionlint ops/market-daily.yml
bash -n ops/market-state.sh
python -B code/cloud_capital.py --publish /tmp/market-daily-local-test
```

### 页面快照与来源

市场页首屏用 `/api/market-explorer?compact=true`，进入资金流向或轮动时再加载 `/api/market-capital` 的融资与港股通历史。旧版完整接口仍可用。历史图谱只返回研究日已有来源的跨市场上市映射；查询图谱引用时，将图谱返回的 `as_of` 与 `source_id` 一起传给 `read_source`。标为 `link_only` 的来源只提供引用，不代表已经读取链接正文。
