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

### 追加：公告与产品进展

离线工具查询 **1.6T 光模块**，研究日选 **2026-12-09**。归档包含 3 家公司、4 份原始披露、8 条分类关系（该查询返回其中 4 条）。打开每项可复核相应 PDF 页。此为精选样例，不能把查不到解释为行业没有披露。

| 文件 | 有证据的判断 | 不得代推 |
| --- | --- | --- |
| [中际旭创业绩说明会 PDF 第 1–2 页](https://static.cninfo.com.cn/finalpage/2026-04-24/1225185699.PDF#page=1) | 1.6T 已量产出货；另有部分客户的公司总体订单 | 未把总体订单明确归到 1.6T |
| [新易盛自愿披露 2026-061](https://static.cninfo.com.cn/finalpage/2026-10-23/1225617676.pdf#page=1)、[2026-069](https://static.cninfo.com.cn/finalpage/2026-11-18/1225678180.PDF#page=1) | 1.6T 从本地归档的「持续放量」披露到「大规模放量」；NPO 批量出货为未来展望 | 不能当成两份独立订单，或说 NPO 已批量出货 |
| [铭普光磁问询回复 PDF 第 14 页](https://static.cninfo.com.cn/finalpage/2026-12-08/1225712047.PDF#page=14) | 1.6T 在样品验证，400G/800G 的小批量出货是另一产品 | 不得把相邻单元格的商业进度归给 1.6T |

仅有巨潮文件日期，未验证开盘/收盘前的精确披露时刻。这批证据按 **文件日期的下一自然日**才允许使用（不是下一交易日，不声称发现时间）；页面同时显示原日期与可用日。不进入旧的 38 只 A 股模型、选股规则、量化回测，也不扩大既有比较试验的结果。数据文件为 `data/ai_atlas/disclosures.json`，收录可回查的短引文而非 PDF 全文。
