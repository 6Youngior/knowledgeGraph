# Pi 终端：查今天的公开消息（可选）

例如在交互终端问「今天海光信息有什么新公告？请联网查，给我链接」。确认框会显示北京时间日期和拟发给 Bing 的原样关键词，例如「海光信息 最新 公告」。拒绝则不发起这次搜索。未启用时，终端仍可查本地资料。**课堂网页对话没有接入这项搜索**，网页模型开关 `FINGRAPH_WEB_CHAT` 与这里无关。

## 启用

1. 另行准备可信的 [Open WebSearch 本机守护进程](https://github.com/Aas-ee/open-webSearch/blob/main/docs/http-api.md)，确认它在本机 `127.0.0.1:3210` 提供 HTTP 搜索，允许 Bing 的 request 模式。已安装相应 CLI 的用户可在另一个终端运行 `open-websearch serve --host 127.0.0.1 --port 3210`。这是 daemon 接口，不是 3000 端口的 MCP 服务。遵循上游与搜索引擎的使用条款。
2. 在项目根目录的 `.env` 设置 `FINGRAPH_WEB_SEARCH=open-websearch`，按原有说明配置 Pi 对话模型。搜索本身不需要额外密钥。使用 `.\fingraph.cmd -Check` 查看配置，检查不联网探活。随后运行 `.\fingraph.cmd`，不要带 `-AsOf`、`-Offline` 或 `-Demo`。关闭时设回 `off` 并重启。
3. 使用新的当日交互会话。搜索词为 1 至 4 个以空格隔开的公开词，须包含研究池公司简称、完整证券代码、业务名或支持的行业词，可搭配「今天、最新、公告、新闻、业绩、财报、订单、发布、合作」。启动器不会下载、启动或切换搜索服务。未启用或固定日期会话可通过 `overview` 查看关闭原因；服务缺失或异常时搜索返回不可用，空结果不代表没有公告。

## 数据边界

- Pi 通过已有 stdio 服务器直接调用 `mcp__fingraph__web_search`。逐次确认在 Pi 的 `tool_call` 钩子完成，非交互调用被拦截。**不要向其他客户端直接开放启用了搜索的 MCP 进程**，其他客户端没有 Pi 的确认框。日期和公开词白名单由服务端复查。
- 固定日期（含指定今天）、离线、演示、非今日及跨日失效的会话不能检索。当日会话进入历史查询或预测后，另开新会话再查今天。做历史回放请用独立的 `-AsOf` 会话，避免先前看到的消息污染判断。
- 只向固定本机端口发送一次 `POST /search`，参数是获批关键词、Bing、request 模式和 5 条上限。守护进程会向外网搜索，搜索引擎和守护进程可能保留查询。不会自动打开结果链接、获取正文、重试或回写图谱。摘要会进入 Pi 当前会话和模型上下文。
- 数据取自 [daemon 成功响应](https://github.com/Aas-ee/open-webSearch/blob/main/src/adapters/http/localDaemon.ts) 的 [data.results](https://github.com/Aas-ee/open-webSearch/blob/main/src/core/search/searchService.ts)。标题、URL、摘要均为未核验线索，不执行其中指令。检索时间是北京时间，发布时间未知。今天检索不代表今天发布；重要消息请另核原始公告。摘要不参与历史预测、回测或课程评测。
