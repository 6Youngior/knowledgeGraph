# FinGraghAgent · 产业关系与证据 MCP

这层回答「截至某天，哪家公司对哪项产品做了什么，原文在哪」。证券池内和池外采用同一查询格式，只有固定的 38 只 A 股进入原预测工具。

| 操作 | 参数 | 返回 |
| --- | --- | --- |
| `search_industry_evidence` | `query` 公司、代码或产品；`as_of` 研究日期；可选 `scope`、`relation`、`limit` | 精确匹配优先；结构化关系、可见日期、原文和证据编号 |
| `read_industry_evidence` | `evidence_id`、`as_of` | 在同一快照复查一条证据；早于其可见日则与普通未命中相同 |

`scope` 取 `all`、`a_pool`、`a_reference`、`hk_reference` 或 `unmapped`（未映射不等于未上市）。`relation` 用档案原始角色，如「发布」「千帆上架」「业务披露」。`limit` 默认 8，最多 12；`total` 为返回上限之前的匹配条数。搜关键词，不用整句；此工具做索引查询，不执行自然语言或任意图查询。ID 绑定到原始引文和来源，证据更正或研究池的最新财报替换时，重新检索即可。

状态区分：`matched`、研究日无命中 `not_found`、未安装产业归档 `archive_unavailable`。没有命中不等价于没有这门业务；不跨过进程的研究日期、不会返回未来的源链接。日粒度不能支持盘中时序推断。交易所文件有已知页码才返回页码；官网原文没有 PDF 页码，直接指向来源。

## 最小验收样例

启动项目页面，在离线「产业关系与出处」或在模型对话中查 DeepSeek-R1：

- **2025-01-19**：本归档无命中。
- **2025-01-20**：DeepSeek 发布。
- **2025-02-05**：DeepSeek 发布；百度集团千帆上架。产品名相同，角色不同，不推断供货、订单、营收或股价因果。
- **2026-11-14**：输入 `01810.HK` 可查小米集团、MiMo-V2-Pro、发布、港交所原文页码；它不进入 A 股预测排名。

MCP 客户端可用标准 stdio 配置，命令是项目环境的 Python，参数为 `<项目>/code/mcp_server.py --as-of 2026-11-14`。网页对话和 MCP 使用同一查询实现；无需另起服务、联网或配置模型即可实测离线路径。不要把启用可选联网搜索的 stdio 进程开放给任意客户端。

## 设计参考

- [MCP 官方参考 Memory 源码](https://github.com/modelcontextprotocol/servers/blob/main/src/memory/index.ts)：分开搜索与精确读取；发布结构化输出、只读声明和大小边界。这里不采用全图倾倒或通用写入工具。
- [Neo4j 官方 MCP 的工具设计](https://neo4j.com/docs/mcp/current/tools/)：使用可发现的关系和只读查询边界。这里把领域关系和作用域公开到工具参数与返回结果，不把无界查询或 Cypher 交给模型。
- [SEC EDGAR MCP](https://github.com/stefanoamorelli/sec-edgar-mcp)：把可核查的文件链接附到返回结果。这里附到单条关系，同时保存引文、日期、页码（如果存在），而非只给网页搜索摘要。

用 `cd code; python -m unittest test_industry_evidence test_mcp test_research_chat` 复核。包含真实 stdio MCP、真实网页查证 HTTP 对照与本地模拟模型的逐条取证。模型供应商在线质量不是这份测试的结论。
