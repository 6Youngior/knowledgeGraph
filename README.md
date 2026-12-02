# FinGragh Agent

面向人工智能产业股票的研究助手。按产品找公司，比较一组股票的历史表现和组合风险，再沿图谱回到财报原文核对业务关系。

终端基于 Pi，通过 MCP 查询图谱、财务、行情和量化结果。股票研究页可以筛选公司、比较市场表现和查看组合的共同业务。[公司业务图谱截图](docs/assets/business-graph.png)

![FinGragh Agent 股票研究工作台](docs/assets/research.png)

## 快速开始

需要 Python 3.11+、Node.js 22.19+。在 Windows 项目根目录安装依赖：

```powershell
.\fingraph.cmd -Setup
```

首次使用，将 `.env.example` 复制为 `.env`，填写 `LLM_API_KEY`。当前终端版本使用 OpenCode Go 的 `deepseek-v4.1-flash`；密钥只保存在本地。

```powershell
.\fingraph.cmd -Check   # 检查本地配置，不调用模型
.\fingraph.cmd          # 启动终端和 Web
```

Pi、Python 环境、会话及配置均放在项目目录。退出终端时，启动器会关闭由它启动的 Web 服务。

可以注册 `FinGragh` 快捷命令，从任意目录启动：

```powershell
.\fingraph.cmd -RegisterCommand
```

重新打开终端后输入 `FinGragh`。这只添加当前 Windows 用户的启动命令，Pi 仍安装在项目内。

## 试着问

```text
在 AI 股票池里找披露过光模块业务的公司，按 20 日涨跌幅排序，附上财报出处。
用中际旭创、新易盛和光迅科技组成一个等权组合，看看最近 60 个交易日的回撤和共同业务。
对比海光信息与浪潮信息最近两个报告期的营业收入和归母净利润。
查看 AI 股票池的五日模型排序，对比量价模型、同池等权和 20 日动量的历史回测。
```

输入 `/web` 可在浏览器中接着看最近的业务筛选、组合股票名单或量化页面。网页组合按 60 个交易日等权计算，MCP 支持指定初始权重与区间。输入 `/usage` 查看模型用量。

## 量化研究

首轮 Qlib 实验覆盖 38 只 A 股和沪深 300 基准，使用截至 2026 年 11 月 12 日的行情，共 49,814 条股票交易日记录。模型采用 Alpha158 和 LightGBM，预测未来五个交易日的相对收益排序。

训练、验证和测试按时间划分。回测模拟在下一交易日收盘成交并计入交易费用，以同池等权和 20 日动量作对照。工作台的组合检查使用前复权行情，按初始权重模拟买入持有，费用为零。

量价基线的测试集平均 Rank IC 为 **0.0037**，排序与实际收益的相关性接近零。图谱特征和历史回放仍在开发。查看已发布的净值、排序和参数无需安装 Qlib。[实验数据与结果](data/quant/)

## 数据与功能

| 资料 | 已整理内容 |
|---|---|
| [财报](data/corpus/) | 40 家公司、303 份去重年报及中报，公开目录保留原始链接和披露日期 |
| 知识图谱 | 225 个实体、236 条关系，记录主营产品、产业归属和模型接入等事实 |
| [工作台行情](data/research_market/) | 38 只 A 股，每只 300 个交易日，截至 2026 年 11 月 12 日 |
| [财务样本](data/finance/) | 5 家公司、206 条报告期记录，保留币种、单位和日期 |

股票池中有 37 家公司已关联图谱。业务筛选覆盖已核对并入图的关系，点击关系可查原文和披露日期。财务聚合表与复权行情为固定快照，工具按资料可用日期过滤查询。[开发计划](docs/ROADMAP.md)

## 项目目录

| 路径 | 内容 |
|---|---|
| [code/agent/](code/agent/) | 项目内终端入口、Pi 扩展与用量记录 |
| [code/](code/) | 知识抽取、图谱查询、金融数据、MCP 与 Web API |
| [data/](data/) | 图谱与证据；[corpus/](data/corpus/) 为财报目录，[finance/](data/finance/) 为财务样本，[quant/](data/quant/) 为量化实验 |
| [visualization/](visualization/) | React、React Flow 和 ECharts 可视化 |
| [docs/](docs/) | 开发计划、方法与实验；[开发说明](docs/DEVELOPMENT.md)包含检查命令 |

## 课程材料

[期中汇报](docs/presentation/FinGraph-期中汇报.pdf) · [讲稿](docs/presentation/TALK.md) · [构建方法](docs/METHOD.md)

以下视频展示期中图谱原型：

https://github.com/user-attachments/assets/ec6aabb3-9543-4a88-8c19-6920ac20c110
