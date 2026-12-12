# 两家公司，哪一天才有足够证据说它们可比？

2026-08-25，高澜股份的中报已经披露。中科曙光此前一条液冷证据距今超过 550 天，本轮暂不能把两者归为同一细分业务。将研究日改到 **08-26**，中科曙光新中报生效，两条路径才同时成立：

| 证券 | 报告期末 | 披露日 | 原始证据 |
|---|---|---|---|
| 高澜股份 | 2026-06-30 | 08-22 | [中报第 11 页](https://static.cninfo.com.cn/finalpage/2026-08-22/1225489302.PDF#page=11)：全生命周期液冷解决方案 |
| 中科曙光 | 2026-06-30 | 08-26 | [中报第 8 页](https://static.cninfo.com.cn/finalpage/2026-08-26/1225507613.PDF#page=8)：曙光数创推出相变浸没液冷基础设施 |

图谱关系是「上市公司在报告中披露该业务」。第二条证据的产品主体是曙光数创。两家公司都披露液冷业务，支持把它们列入候选同行；不证明直接供销关系、相同产品主体或等量收入敞口。过期只表示缺少近期确认。日期依据公告日期，没有精确到盘中时刻。

## 查一条边

在仓库根目录执行，不联网。输出包含该日期以前的来源、页码、原句、抽取方式、原文指纹及状态。active 表示当前有效，superseded 表示已被同一业务的新证据替换，expired 表示超出 550 天。

~~~sh
python -X utf8 code/graph_lineage.py --as-of 2026-08-25 --symbols 300499.SZ 603019.SH --category liquid-cooling
python -X utf8 code/graph_lineage.py --as-of 2026-08-26 --symbols 300499.SZ 603019.SH --category liquid-cooling
~~~

## 哪些检查能复现？

~~~sh
python -X utf8 code/graph_lineage.py --no-refresh
python -X utf8 code/graph_lineage.py
python -X utf8 code/test_graph_lineage.py
~~~

- 第一条只审计冻结基础图 336 条、人工补录 54 条和同业补录 1 条，合计 391 条业务观察，来自 256 份报告、73 组公司与业务关系。原始预测与对照不因此更新。
- 第二条把独立的 industry_refresh.json 也纳入审计。检查目录、公司、报告期末、公告与可用日、页码范围、来源链接、PDF 与解析全文摘要字段、来源唯一性、原图和补录层是否原样保留。字段匹配不等于重新读过 PDF。新增材料须单独核对业务语义。
- originals_by_period 是各期完整原件数，periods 是其中用于业务图谱的报告数。2024 年报和 2025 中报的原件仅 10 和 8 份，进入图谱的仅 9 和 7 份。对缺材料的季度，不能将“未检出”写成“不经营该业务”。

## 本地 PDF 实证

按[资料恢复说明](README.md)安装文档依赖。缓存文件名为 SHA256.pdf。仅检查本地已有文件，不下载、不发布原件。先核对 PDF 字节摘要和解析全文摘要，再逐条检查所标页码是否包含完整引文。未提供缓存时 pdf_checks 为 null；缓存不全时列出实查报告 ID、核对引文数及缺失报告数。严格模式缺一份即失败。

~~~sh
python -X utf8 code/graph_lineage.py --pdf-cache .fingraph/filing-pdfs
python -X utf8 code/graph_lineage.py --pdf-cache .fingraph/filing-pdfs --require-all
~~~
