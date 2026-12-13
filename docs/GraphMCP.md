# A 股与港股业务图谱接入说明

[扩展版图谱与自选](MarketWatch.md) 已更新。下文的节点数和排名为初版口径。2026-12-11 扩展快照含 6,067 个节点、6,985 条边和 2,055 条来源记录，其中产业链覆盖 5,213 个主体、5,404 条关系。原轮动回放仍使用 38 股。

新增 `sector_timing(category="ups",pool="expanded",limit=20)` 可查看扩展 99 股池。主力 20 日用 `capital_rotation(metric="main",category="biz:ups",window=20)` 查固定归档，或用 `sector_connections(category="ups",window=20)` 追溯分项。2025 等权缺报价的复牌公告见 `rotation_replay(year=2025)` 的 quote_gaps。

[先接入本地 MCP](industry-mcp.md#接入自己的-mcp-客户端)。市场工具和产业证据用同一个 `code/mcp_server.py`。下文示例需要把配置里的 `--as-of` 改为 `2026-12-11` 后重启客户端中的服务。这个市场快照采集于次日；[市场监控网页](http://127.0.0.1:8000/watchlist)需要单独启动网页服务。

## 联调顺序

1. 调 sector_rotation(as_of="2026-12-11", category="晶圆代工")。按当日仍在 550 天证据窗口内的财报构建同业组。至少三家公司有首尾报价才排名。按近 20 个 A 股交易日等权涨幅，晶圆代工从五个交易日前第 6 升到第 2，涨 10.43%。成分可变，各组可重叠。
2. 调 business_market_graph(category="foundry")。从业务沿 DISCLOSES_BUSINESS 反向到晶合集成、华虹宏力、中芯国际，按 source_ids 查 sources，分别对应半年报第 11、9、11 页。沿 LISTED_AS 到 5 个证券节点，再沿 HAS_RETURN 和 HAS_FLOW 查各自观测。未覆盖用 missing 表示。完整导出有 185 个节点、186 条边，其中 66 条为财报业务边。相同公司 ID 可用于前端去重，港股无资金流。静态上市映射未做历史版本管理。
3. 调 sector_fund_flow(window=5)。晶圆代工三家中两家净流入，合计约 0.58 亿元。光器件涨幅第一但近五日合计净流出 4.21 亿元。支持 1、5、20 日，东方财富 f52 主力净额按元计，与大单及超大单分项核对。不能推断具体机构身份。窗口缺数据返回空值或明确报错。
4. 调 cross_listing_returns()。中芯国际两个市场共同交易区间为 11 月 13 日到 12 月 11 日，人民币涨幅 8.00%，港元涨幅 3.15%。这个接口对齐共同交易日，图节点则按各自市场最近 20 日。收益差不能当作换汇后的价差。
5. 可选调 rotation_replay(year=2025, period=1) 核对首期股票与净值。period=0 仅取摘要。

## 数据及复现

Python 3.11+，在仓库根目录执行。前两个导出只用标准库。MCP 按原项目安装依赖。

```sh
python -X utf8 code/market_graph.py > market_graph.json
python -X utf8 code/rotation.py > replay.json
python -m pip install -r code/requirements-lock.txt -r code/requirements-agent.txt
python -m unittest discover -s code -p test_mcp.py
python code/mcp_server.py --as-of 2026-12-11
```

data/rotation.json 保存腾讯行情 38 只 A 股和 3 只港股的 19,282 条收盘价。请求前复权，36 只返回 qfqday、5 只返回 day，保留原字段名和请求 URL。data/flows.json 保存 9 月 11 日起 2,280 条净额。code/collect_rotation.py 固定行情区间，code/collect_flows.py 用 curl 取滚动最近 60 日。重新采集会覆盖对应文件，历史价格可能修订，请保留原快照。两地映射见 code/market_graph.py 内公告链接。公开发布前请确认数据授权。

## 展示边界

图谱可让 Codex 或 RAG 复用同一组有日期、可回查原页的关系，再算行情。原仓库同答对的 7 道题查档 65 对 118 页，9 题首轮正确数为图谱 7、BM25 加核对 8。这组页数对照不衡量市场轮动工具的准确率。

附加回放每年独立起算，取最强业务组等权，次日收盘进入，每 5 个交易日全换。对照在相同有财报和报价的池中取相同数量的个股动量前列，也使用图谱定义的池。单边 10 基点，均为历史模拟。

|区间|期数|业务轮动|个股动量|轮动期末采样最大回撤|
|---|---:|---:|---:|---:|
|2025-02-10 至 12-30|44|+99.92%|+74.71%|36.63%|
|2026-01-06 至 12-10|45|−12.68%|−8.03%|57.82%|

单边改为 30 基点，两段轮动分别为 +67.66%、−27.07%。2025 同池等权有 7 期缺报价，净收益留空。历史成分有事后选样偏差，未模拟整手、涨跌停、交易冲击，期内回撤可能更大。资金流未参与交易信号。该实验不能证明稳定超额收益或支持实盘决策。
