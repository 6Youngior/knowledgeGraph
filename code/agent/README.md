# 查最新：用 FinGraghAgent 搜索公开消息（可选）

**普通研究对话只用截至研究日可见的资料。** 需要了解今天的公开消息时，在[研究对话](http://127.0.0.1:8000/chat)点「查最新」，输入 `寒武纪 最新 公告`，核对关键词后点「确认发给 Bing」。每次确认都启动独立的 Pi 会话，不带入对话记录，结果也不进入原对话。即使正在回放一月的案例，本次检索也会单独标出北京时间的今天。

## 启用

1. 按[项目说明](../../README.md#启动-agent-对话)配置自己的工具调用模型。另行准备可信的 [Open WebSearch 本机守护进程](https://github.com/Aas-ee/open-webSearch/blob/main/docs/http-api.md)。已安装相应 CLI 可在另一个终端运行 [`open-websearch serve`](https://github.com/Aas-ee/open-webSearch#readme)，使用默认地址 `127.0.0.1:3210`，允许 Bing 的 request 模式。这是 HTTP daemon 接口，不是 3000 端口的 MCP 服务。遵循上游与搜索引擎的使用条款。
2. 在根目录 `.env` 设置 `FINGRAPH_WEB_SEARCH=open-websearch`。不要设置 `FINGRAPH_AS_OF` 或使用离线模式。用 `.\start.cmd chat`（Windows）或 `python3 code/launch.py chat`（macOS / Linux）启动或重启网页。关闭时改回 `off` 并重启。
3. 关键词以空格分隔，最多 4 个。需包含研究池公司简称、完整证券代码、业务名或支持的行业词，可搭配「今天、最新、公告、新闻、业绩、财报、订单、发布、合作」。请勿输入隐私信息。

启动器不会下载、启动或探测搜索服务。按钮可见表示已启用，服务不可用时会明确报错。空结果不能说明没有相关公告。搜索本身无需额外密钥，模型调用仍按已配置的服务计费。

使用交互终端时可运行 `.\fingraph.cmd`（不加 `-AsOf`、`-Offline` 或 `-Demo`），问「今天海光信息有什么新公告？请联网查，给我链接」。Pi 会逐次显示拟发送的关键词并要求确认。终端会话一旦进入历史研究或预测，请另开会话再查今天。

## 数据边界

- 网页经独立的 `POST /api/research/pi-chat/today` 请求创建一次性 Pi 会话，只给模型开放 GraphMCP 的 `web_search`。仅接受北京时间今天、明确确认和白名单内的原样关键词。不接受会话 ID、历史消息或自选服务地址。固定研究日的服务（含固定为今天）、离线、演示和跨日失效的请求均不能搜索。
- Pi 与 MCP 双重核对。只向 `127.0.0.1:3210/search` 提交一次获批关键词、Bing、request 模式和 5 条上限。不会追踪重定向、自动打开结果链接、获取正文、改写搜索词或回写图谱。不要把启用搜索的 MCP 进程直接开放给其他客户端，它们没有相同的确认流程。
- 关键词和搜索摘要会进入本次模型上下文；守护进程与搜索引擎也可能保留查询。标题、URL 和摘要来自 [daemon 响应](https://github.com/Aas-ee/open-webSearch/blob/main/src/adapters/http/localDaemon.ts)的 [data.results](https://github.com/Aas-ee/open-webSearch/blob/main/src/core/search/searchService.ts)。**检索时间不等于发布时间。** 摘要仅是未核验的线索，请核对原始公告。结果不参与历史预测、回测或课程评测。

## 本机验收

安装好项目对话依赖及 Playwright Chromium 后，保持 3210 端口空闲，运行 `python code/check_today_browser.py`。测试用临时服务代替模型供应商和搜索守护进程，实际经过网页、Pi 和 GraphMCP，不读取项目密钥，不向 Bing 发送请求，也不能据此判断外部搜索服务可用。
