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
