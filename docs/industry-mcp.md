# 用 MCP 查产业证据

**中际旭创的 1.6T 光模块已量产出货。能说它拿到了 1.6T 全年订单吗？**

不能仅凭这份记录下结论。同一场业绩说明会上，两次回答说的是不同对象：

| 工具查到的关系 | 中际旭创原文 | 能确认什么 |
| --- | --- | --- |
| 1.6T 光模块 → 量产出货 | [「公司的 1.6T 产品已经在量产出货」](https://static.cninfo.com.cn/finalpage/2026-04-24/1225185699.PDF#page=1) | 第 1 页，明确说到产品 |
| 公司总体订单 → 取得订单 | [「公司已接到部分客户 2026 年全年的订单。」](https://static.cninfo.com.cn/finalpage/2026-04-24/1225185699.PDF#page=2) | 第 2 页，没说订单属于哪个产品 |

记录表落款 **2026-04-24**。归档没有精确的公开时刻，为避免用到收盘后才可见的信息，这批公告到**下一自然日**才纳入查询。换研究日重查同一家公司，就能看出区别。

## 在 Windows 上跑一遍

不需要模型、API Key、网页服务器或 PDF 全文索引。首次安装依赖需要联网。用 Python 3.11+，在项目根目录打开 PowerShell：

```powershell
if (-not (Test-Path '.venv\Scripts\python.exe')) { python -m venv .venv }
.\.venv\Scripts\python.exe -m pip install -r code/requirements-lock.txt -r code/requirements-agent.txt
.\.venv\Scripts\python.exe -X utf8 docs/examples/industry_mcp.py --as-of 2026-04-24
.\.venv\Scripts\python.exe -X utf8 docs/examples/industry_mcp.py --as-of 2026-04-25
```

[示例客户端](examples/industry_mcp.py) 每次独立启动一个本地 MCP 进程，按证券代码 `300308.SZ` 分别查询「量产出货」和「取得订单」，再用返回的证据编号核对原文。实测结果：

| 研究日 | 量产出货 | 取得订单 |
| --- | --- | --- |
| 04-24 | `not_found`，0 条 | `not_found`，0 条 |
| 04-25 | `matched`，1 条，产品级 | `matched`，1 条，公司级 |

未命中只说明当时的归档里查不到。要在网页核对，另行[启动项目](../README.md#在-windows-打开网页)，在[研究对话](http://127.0.0.1:8000/chat)的「离线查证」选「产业关系与出处」，输入 `300308.SZ`。网页按公司查询，还会列出其他已披露的业务。

## 接入自己的 MCP 客户端

对支持 `mcpServers` 的客户端，在同一窗口运行以下命令，复制输出中的 `fingraph` 项到现有配置。命令会填入本机的绝对路径，不会改动客户端设置。

```powershell
.\.venv\Scripts\python.exe -X utf8 docs/examples/industry_mcp.py --config
```

例如，项目位于 `D:\FinGraghAgent` 时，配置如下：

```json
{
  "mcpServers": {
    "fingraph": {
      "command": "D:\\FinGraghAgent\\.venv\\Scripts\\python.exe",
      "args": ["-X", "utf8", "D:\\FinGraghAgent\\code\\mcp_server.py", "--as-of", "2026-04-25"],
      "env": {"FINGRAPH_OFFLINE": "1"}
    }
  }
}
```

客户端通过标准输入输出（stdio）启动[本地服务](../code/mcp_server.py)，不用填网址。产业证据和[市场图谱工具](GraphMCP.md)共用这个进程。网页上的研究日不控制它。

**验证接入。** 在客户端选择 `search_industry_evidence`，传入：

```json
{"query":"300308.SZ","relation":"量产出货","as_of":"2026-04-25"}
```

取结果的 `rows[0].evidence_id` 调用 `read_industry_evidence`。当前归档可直接用：

```json
{"evidence_id":"industry:a9d02a070a98d362e9ff7bee","as_of":"2026-04-25"}
```

应当读回第 1 页原文。把工具参数 `as_of` 改为 `2026-04-24`，同一个编号只会返回未命中。改为 `2026-04-26` 则超过进程的 `--as-of` 上限，调用会报错。**做严格的历史演示时，先把进程上限设成研究日，重启服务并新开对话**，避免客户端保留后来看到的内容。

## 工具参数与范围

| 操作 | 参数 | 返回 |
| --- | --- | --- |
| `search_industry_evidence` | `query` 公司、代码或产品；`as_of` 研究日期；可选 `scope`、`relation`、`limit` | 精确匹配优先；结构化关系、可见日期、原文和证据编号 |
| `read_industry_evidence` | `evidence_id`、`as_of` | 在同一快照复查一条证据；早于其可见日则与普通未命中相同 |

`scope` 取 `all`、`a_pool`、`a_reference`、`hk_reference` 或 `unmapped`（未映射不等于未上市）。`relation` 用档案原始角色，如「发布」「千帆上架」「业务披露」。`limit` 默认 8，最多 12；`total` 为返回上限之前的匹配条数。搜关键词，不用整句；此工具做索引查询，不执行自然语言或任意图查询。ID 绑定到原始引文和来源，证据更正或研究池的最新财报替换时，重新检索即可。

状态区分：`matched`、研究日无命中 `not_found`、未安装产业归档 `archive_unavailable`。没有命中不等价于没有这门业务；不跨过进程的研究日期、不会返回未来的源链接。日粒度不能支持盘中时序推断。交易所文件有已知页码才返回页码；官网原文没有 PDF 页码，直接指向来源。

## 再查其他公司和产品

启动项目页面，在离线「产业关系与出处」或在模型对话中查 DeepSeek-R1：

- **2025-01-19**：本归档无命中。
- **2025-01-20**：DeepSeek 发布。
- **2025-02-05**：DeepSeek 发布；百度集团千帆上架。产品名相同，角色不同，不推断供货、订单、营收或股价因果。
- **2026-11-14**：输入 `01810.HK` 可查小米集团、MiMo-V2-Pro、发布、港交所原文页码；它不进入 A 股预测排名。

## 设计参考

- [MCP 官方参考 Memory 源码](https://github.com/modelcontextprotocol/servers/blob/main/src/memory/index.ts)：分开搜索与精确读取；发布结构化输出、只读声明和大小边界。这里不采用全图倾倒或通用写入工具。
- [Neo4j 官方 MCP 的工具设计](https://neo4j.com/docs/mcp/current/tools/)：使用可发现的关系和只读查询边界。这里把领域关系和作用域公开到工具参数与返回结果，不把无界查询或 Cypher 交给模型。
- [SEC EDGAR MCP](https://github.com/stefanoamorelli/sec-edgar-mcp)：把可核查的文件链接附到返回结果。这里附到单条关系，同时保存引文、日期、页码（如果存在），而非只给网页搜索摘要。

在项目根目录用 `.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s code -p test_mcp.py` 复核。包含真实 stdio MCP、真实网页查证 HTTP 对照与本地模拟模型的逐条取证。模型供应商在线质量不是这份测试的结论。

## 公告与产品进展

离线工具查询 **1.6T 光模块**，研究日选 **2026-12-10**。归档包含 3 家公司、4 份原始披露、8 条分类关系（该查询返回其中 4 条）。打开每项可复核相应 PDF 页。此为精选样例，不能把查不到解释为行业没有披露。

| 文件 | 有证据的判断 | 不得代推 |
| --- | --- | --- |
| [中际旭创业绩说明会 PDF 第 1–2 页](https://static.cninfo.com.cn/finalpage/2026-04-24/1225185699.PDF#page=1) | 1.6T 已量产出货；另有部分客户的公司总体订单 | 未把总体订单明确归到 1.6T |
| [新易盛自愿披露 2026-061](https://static.cninfo.com.cn/finalpage/2026-10-23/1225617676.pdf#page=1)、[2026-069](https://static.cninfo.com.cn/finalpage/2026-11-18/1225678180.PDF#page=1) | 1.6T 从本地归档的「持续放量」披露到「大规模放量」；NPO 批量出货为未来展望 | 不能当成两份独立订单，或说 NPO 已批量出货 |
| [铭普光磁问询回复 PDF 第 14 页](https://static.cninfo.com.cn/finalpage/2026-12-09/1225714602.PDF#page=14) | 1.6T 在样品验证，400G/800G 的小批量出货是另一产品 | 不得把相邻单元格的商业进度归给 1.6T |

仅有巨潮文件日期，未验证开盘/收盘前的精确披露时刻。这批证据按 **文件日期的下一自然日**才允许使用（不是下一交易日，不声称发现时间）；页面同时显示原日期与可用日。不进入旧的 38 只 A 股模型、选股规则、量化回测，也不扩大既有比较试验的结果。数据文件为 `data/ai_atlas/disclosures.json`，收录可回查的短引文而非 PDF 全文。

### 同源 PDF 找页测试：图谱什么时候有用？

[逐题结果、PDF 页数和 SHA-256](../data/ai_atlas/disclosure_retrieval_audit.json)。从上面四个官方链接下载原始 PDF（不把原 PDF 放在仓库中），用 Poppler 运行：

```sh
python code/audit_disclosure_retrieval.py --pdf-dir /path/to/original-pdfs
```

- **先验出处核验**：四份原件 **141 页**，8 条引文都能在所标 PDF 页中找到。铭普光磁的早期链接直连返回 404，现用巨潮 **12 月 9 日**仍可下载的版本，PDF 第 14 页同样能核对；保守可用日因此改为 **12 月 10 日**。
- **图谱已收录的五个查询**：同一日期过滤、同一允许的公司和公告；每题前 5 页覆盖全部所需证据的题数，图谱 **5/5**，全 PDF 逐页 BM25 **1/5**。不限前 5 页时两个方法都能找到所有指定页；按每题阅读到最后一个必要证据页的顺序求和，为 **11 vs 81 页**。同一文件或题意反复出现，不是五个独立样本。此数字不含建图和人工摘录成本。
- **没有入图的三个真实查询**（回购、汇兑、400G/800G 小批量出货）：图谱 **0/3**，BM25 **3/3**，所需页都在第一位。图谱未命中应回到原文全文检索，不能当成事实不存在。

这是有意诊断覆盖内外的 **找页测试**。全文组按中文一、二字和英文数字词元用 BM25 排序，查询词经人工固定；图谱组使用对应的规范主题。双方均不生成答案，也未参与独立盲测。图谱由同一批公告人工建成，不能据此声称比生成式 RAG、向量或混合检索普遍更强；没有做盈利或预测比较。

### 图谱只回答了半个问题：按原公告补查

`search_disclosure_pages(as_of, symbol, query, document="", limit=3)` 按完整证券代码和关键词查已知公告页，最多五页。与网页「公告正文补查」共用实现。先用图谱确定公司、产品阶段和出处，再单独搜索没有入图的子问。用户说「同一份」时，以原始链接的 PDF 文件名限定，不从其他文件拼接。返回的是候选原文、文件日期、保守可用日和 PDF 页，不是模型的事实判定。

当前仓库随附这四份公告的逐页全文索引 `data/runtime/disclosure_pages.json`，无需下载原件或额外运行命令即可检索。维护时如需重新生成，将上面四份公告以链接中的原文件名放进同一个目录，确保 `pdftotext`（Poppler）在 PATH：

```sh
python code/disclosure_search.py --pdf-dir "/path/to/original-pdfs"
```

脚本核对四个 SHA-256 和页数后原子写入 `data/runtime/disclosure_pages.json`；运行期只读索引，不联网。没有指定范围内的可见文档时返回 `no_visible_documents`；有文档但没有匹配片段时返回 `not_found`。普通定期财报仍使用原来的 `search_historical_filings` / `read_historical_filing`，此索引不声称覆盖全市场。

**验收（无需模型）：** 研究日 `2026-11-19`，查「1.6T 光模块」，新易盛在 [2026-069 第 1 页](https://static.cninfo.com.cn/finalpage/2026-11-18/1225678180.PDF#page=1) 公开大规模放量。再用证券代码 `300502.SZ`、关键词 `回购 股数 成交总金额`、文件 `1225678180.PDF` 补查 [第 2 页](https://static.cninfo.com.cn/finalpage/2026-11-18/1225678180.PDF#page=2)：已回购 **4,216,253 股，成交 799,863,809.47 元，不含交易费用**；8 亿至 10 亿元是计划，不是实付。切到 `2026-11-18`，同一文件两页均不能作为研究证据；图谱仍可返回日期更早的记录。此用例只验证证据路径和日期边界，不是生成式 RAG 胜率。
