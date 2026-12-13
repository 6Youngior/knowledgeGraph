/**
 * FinGraphAgent 的终端品牌、网页定位与工具调用联动。
 *
 * 仅使用 Pi 官方扩展接口：
 * - TUI 启动页与终端标题
 * - /web：检查 FINGRAPH_WEB_URL 的 /api/health 后打开现有网页
 *
 * 研究工具由 MCP 提供，/usage 由用量扩展提供。
 */

import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";
import { truncateToWidth, visibleWidth } from "@earendil-works/pi-tui";
import open from "open";
import { comparePeers } from "../src/compare.mjs";
import { WORDMARK } from "../ui/wordmark.ts";
import { PRODUCT_NAME, WORDMARK_GAP } from "../src/branding.mjs";

export { PRODUCT_NAME };
export const PRODUCT_DESCRIPTION = "金融知识图谱智能体";
export const PRODUCT_VERSION = "0.2.0";

type ThemeLike = {
  fg: (color: string, text: string) => string;
};

type HeaderContext = {
  model?: { name?: string; id?: string };
};

function getModelLabel(ctx: HeaderContext): string {
  if (process.env.FINGRAPH_OFFLINE === "1") return "本地研究模式";
  const name = ctx.model?.name?.trim();
  if (name) return name;
  const id = ctx.model?.id?.trim();
  return id || "未选择模型";
}

function getResearchDate(): string {
  const value = (process.env.FINGRAPH_AS_OF ?? "").trim();
  return /^\d{4}-\d{2}-\d{2}$/.test(value) ? value : "未设置";
}

function getWebUrl(): string {
  const raw = (process.env.FINGRAPH_WEB_URL ?? "").trim();
  if (!raw) {
    throw new Error("未设置 FINGRAPH_WEB_URL，请由启动器配置研究网页地址");
  }

  let parsed: URL;
  try {
    parsed = new URL(raw);
  } catch {
    throw new Error("FINGRAPH_WEB_URL 不是有效 URL");
  }
  if (!["http:", "https:"].includes(parsed.protocol)) {
    throw new Error("FINGRAPH_WEB_URL 只允许 http:// 或 https://");
  }
  if (parsed.username || parsed.password) {
    throw new Error("FINGRAPH_WEB_URL 不应包含用户名或密码");
  }
  return parsed.toString().replace(/\/$/, "");
}

export function buildHeader(theme: ThemeLike, ctx: HeaderContext): {
  invalidate(): void;
  render(width: number): string[];
} {
  const accent = (text: string) => theme.fg("accent", text);
  const muted = (text: string) => theme.fg("muted", text);
  const model = getModelLabel(ctx);
  const asOf = getResearchDate();

  return {
    invalidate() {},
    render(width: number): string[] {
      const columns = Math.max(1, width);
      const indent = columns >= 24 ? "  " : "";
      const wide = WORDMARK.finGragh.map((line, row) =>
        accent(line) + WORDMARK_GAP + theme.fg("mdHeading", WORDMARK.agent[row]));
      const wideWidth = visibleWidth(WORDMARK.finGragh[0] + WORDMARK_GAP + WORDMARK.agent[0]);
      const logo = columns >= wideWidth
        ? wide
        : columns >= visibleWidth(WORDMARK.finGragh[0]) + indent.length
          ? [...WORDMARK.finGragh.map(accent), "", ...WORDMARK.agent.map(line => theme.fg("mdHeading", line))]
          : columns >= visibleWidth(WORDMARK.compact[0]) + indent.length
            ? WORDMARK.compact.map(accent)
            : [];
      const fit = (line: string) => truncateToWidth(indent + line, columns);
      const logoIndent = columns >= wideWidth && columns < wideWidth + indent.length ? "" : indent;
      return [
        "",
        ...logo.map(line => truncateToWidth(logoIndent + line, columns)),
        "",
        fit(`${accent(PRODUCT_NAME)}  ${muted(PRODUCT_VERSION)}  ·  ${PRODUCT_DESCRIPTION}`),
        fit(`${model}  ${muted("·")}  研究日期 ${asOf}`),
        fit(`${accent("/forecast")} 五日预测   ${accent("/web")} 打开研究页${process.env.FINGRAPH_OFFLINE === "1" ? "" : `   ${accent("/model")} 模型   ${accent("/usage")} 用量`}`),
        "",
      ];
    },
  };
}

export default function fingraphExtension(pi: ExtensionAPI) {
  let currentEvent: string | undefined;
  let researchView: "desk" | "quant" | "forecast" | "peers" | undefined;
  let businessQuery: string | undefined;
  let portfolioSymbols: string[] | undefined;
  let forecastDate: string | undefined;
  let forecastSymbols: string[] | undefined;
  let peerSelection: { date: string; business: string; symbols?: string } | undefined;
  const offline = process.env.FINGRAPH_OFFLINE === "1";
  const demoDate = process.env.FINGRAPH_DEMO_DATE;
  let historical = false;
  let searchClaimed = false;
  pi.on("tool_call", async (event, ctx) => {
    if (!event.toolName.startsWith("mcp__fingraph__")) return;
    const { as_of, query } = event.input as Record<string, unknown>;
    const today = new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Shanghai" });
    if (event.toolName !== "mcp__fingraph__web_search") {
      if ((as_of && as_of !== today) || /__(?:stock_outlook|five_day_forecast|quant_research|optical_event_research)$/.test(event.toolName)) {
        historical = true;
      }
      return;
    }
    // A disposable RPC session may spend exactly one explicit browser confirmation.
    const web = ctx.mode === "rpc" && process.env.FINGRAPH_WEB_RPC === "1";
    if (offline || demoDate || historical || forecastDate || peerSelection || (!web && ctx.mode !== "tui") ||
        process.env.FINGRAPH_WEB_SEARCH !== "open-websearch" || process.env.FINGRAPH_PINNED_AS_OF === "1" ||
        getResearchDate() !== today || as_of !== today || typeof query !== "string" ||
        !/^[a-zA-Z0-9.\u4e00-\u9fff]{1,20}(?: [a-zA-Z0-9.\u4e00-\u9fff]{1,20}){0,3}$/u.test(query)) {
      return { block: true, reason: "仅允许当日独立交互研究。历史回放、预测、离线或非交互会话不联网。" };
    }
    if (web) {
      if (searchClaimed || query !== process.env.FINGRAPH_APPROVED_SEARCH) {
        return { block: true, reason: "网页只允许本次确认的关键词，不能改写或重复检索。" };
      }
      searchClaimed = true;
      return;
    }
    let approved = false;
    try {
      approved = await ctx.ui.confirm("向 Bing 发送这次公开检索词？", today + "（北京时间） · " + query);
    } catch { /* A closed UI never grants permission. */ }
    if (!approved) return { block: true, reason: "未获本次搜索许可，请勿重试。" };
  });
  pi.on("session_start", async (event, ctx) => {
    historical = event.reason !== "startup" && event.reason !== "new";
    currentEvent = undefined;
    researchView = undefined;
    businessQuery = undefined;
    portfolioSymbols = undefined;
    forecastDate = undefined;
    forecastSymbols = undefined;
    peerSelection = undefined;
    if (ctx.mode !== "tui") return;
    ctx.ui.setHeader((_tui, theme) => buildHeader(theme, ctx));
    ctx.ui.setTitle(`${PRODUCT_NAME} · ${PRODUCT_DESCRIPTION}`);
    ctx.ui.setStatus("fingraph", offline ? "/forecast · /compare · /peers · /financials · /web" : "/forecast · /compare · /peers · /financials · /web · /model · /usage");
    ctx.ui.setWidget("fingraph-estimates", undefined);
    if (offline && demoDate && event.reason === "startup") {
      await showForecast(demoDate, ctx);
      if (forecastDate === demoDate) await showResearchPage("", ctx);
    }
  });

  function selectForecast(result: { as_of: string; requested_symbols?: unknown }) {
    currentEvent = undefined;
    researchView = "forecast";
    forecastDate = result.as_of;
    forecastSymbols = Array.isArray(result.requested_symbols)
      ? result.requested_symbols.filter((symbol): symbol is string => typeof symbol === "string" && /^\d{6}\.(SH|SZ)$/.test(symbol))
      : undefined;
  }

  function allowResearchDate(date: string, ctx: ExtensionContext) {
    const ceiling = getResearchDate();
    if (date !== ceiling) historical = true;
    if (date === "latest" || !/^\d{4}-\d{2}-\d{2}$/.test(ceiling) || date <= ceiling) return true;
    ctx.ui.notify(`当前会话只查截至 ${ceiling} 的资料。`, "warning");
    return false;
  }

  async function showForecast(date: string, ctx: ExtensionContext) {
    if (date !== "latest" && !/^\d{4}-\d{2}-\d{2}$/.test(date)) {
      ctx.ui.notify("用法 /forecast [YYYY-MM-DD]，省略日期则查询最近预测。", "warning");
      return;
    }
    if (!allowResearchDate(date, ctx)) return;
    try {
      if (date === "latest" && process.env.FINGRAPH_PINNED_AS_OF === "1") {
        const calendar = await fetch(`${getWebUrl()}/api/forecast/dates`, { signal: AbortSignal.timeout(8000) });
        if (!calendar.ok) throw new Error("无法读取可用的预测日期。");
        const payload = await calendar.json();
        const closest = payload.dates?.findLast((day: string) => day <= getResearchDate());
        if (!closest) throw new Error("该研究日及之前暂无预测。");
        date = closest;
      }
      const response = await fetch(`${getWebUrl()}/api/forecast/${date}`, { signal: AbortSignal.timeout(8000) });
      if (!response.ok) throw new Error(response.status === 404 ? "这一天没有可用的预测。" : `研究服务返回 HTTP ${response.status}`);
      const result = await response.json();
      if (!Array.isArray(result.predictions) || !result.predictions.length) throw new Error("暂无可用排序。");
      selectForecast(result);
      const lines = [
        `### ${result.as_of} · AI 股票五日预测`,
        `行情截至 ${result.as_of} · ${result.predictions.length} 只股票参与排序`,
        "", "| 排名 | 公司 | 预计五日变化 |", "| --- | --- | --- |",
      ];
      for (const row of result.predictions.slice(0, 3)) {
        const estimate = row.forecast_pct?.at(-1);
        const change = typeof estimate === "number" ? `${estimate >= 0 ? "+" : ""}${estimate.toFixed(2)}%` : "—";
        lines.push(`| ${row.rank ?? "—"} | ${row.name} (${row.symbol}) | ${change} |`);
      }
      const evidenceCount = result.graph?.sources?.length ?? 0;
      lines.push("", `基于本地 ${result.model} 模型。输入 \`/web\` 查看曲线${evidenceCount ? "、业务关系和财报依据" : ""}。`);
      pi.sendMessage({ customType: "fingraph-forecast", content: lines.join("\n"), display: true }, { triggerTurn: false });
    } catch (error) {
      ctx.ui.notify(error instanceof Error ? error.message : "研究服务不可用。", "warning");
    }
  }

  pi.registerCommand("forecast", {
    description: "显示 AI 股票未来五个交易日排序，可指定研究日期",
    handler: async (args, ctx) => showForecast(args.trim() || "latest", ctx),
  });

  function peerArguments(parts: string[]) {
    const last = parts.at(-1) ?? "";
    const symbols = /^\d{6}\.(?:SH|SZ)(?:,\d{6}\.(?:SH|SZ))*$/i.test(last) ? parts.pop()!.toUpperCase() : undefined;
    return { business: parts.join(" "), symbols };
  }

  pi.registerCommand("compare", {
    description: "按同日财报证据筛选同行，对比第五日预测与量价基线",
    async handler(args, ctx) {
      const [asOf, ...parts] = args.trim().split(/\s+/);
      const { business, symbols } = peerArguments(parts);
      if (!/^\d{4}-\d{2}-\d{2}$/.test(asOf) || !business) {
        ctx.ui.notify("用法 /compare 2026-10-19 液冷设备与系统 [300499.SZ,603019.SH]", "warning");
        return;
      }
      if (!allowResearchDate(asOf, ctx)) return;
      try {
        const result = await comparePeers(getWebUrl(), asOf, business, symbols);
        selectForecast({ as_of: asOf, requested_symbols: result.symbols });
        pi.sendMessage({ customType: "fingraph-compare", content: result.content, display: true }, { triggerTurn: false });
      } catch (error) {
        ctx.ui.notify(error instanceof Error ? error.message : "无法比较同行。", "warning");
      }
    },
  });

  pi.registerCommand("peers", {
    description: "查看图谱已记录的历史同业、财报和五日涨跌",
    async handler(args, ctx) {
      const [asOf, ...parts] = args.trim().split(/\s+/);
      const { business, symbols } = peerArguments(parts);
      if (!/^\d{4}-\d{2}-\d{2}$/.test(asOf) || !business) {
        ctx.ui.notify("用法 /peers 2023-06-30 光模块 [逗号分隔的候选证券代码]", "warning");
        return;
      }
      if (!allowResearchDate(asOf, ctx)) return;
      try {
        const query = new URLSearchParams({ as_of: asOf, business });
        if (symbols) query.set("symbols", symbols);
        const response = await fetch(`${getWebUrl()}/api/stocks/peers?${query}`, {
          signal: AbortSignal.timeout(8000),
        });
        const result = await response.json();
        if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "无法查询该日期的同行。");
        currentEvent = undefined;
        researchView = "peers";
        peerSelection = { date: result.as_of, business: result.business, symbols };
        if (!result.ranked.length) {
          ctx.ui.notify("所选公司在这个日期没有已入图的业务证据。输入 /web 可切换日期。", "info");
          return;
        }
        const lines = [
          `${result.as_of} · ${result.business} · 图谱有证据 ${result.ranked.length}/${result.candidate_count} 家`,
          `过去五日 ${result.start_date} 至 ${result.end_date}`,
          "", "| 公司 | 五日涨跌 | 财报依据 |", "| --- | ---: | --- |",
        ];
        for (const row of result.ranked) {
          const value = row.five_day_change_pct;
          const change = typeof value === "number" ? `${value >= 0 ? "+" : ""}${value.toFixed(2)}%` : "—";
          const source = row.evidence;
          lines.push(`| ${row.name} (${row.symbol}) | ${change} | [${source.title} · 第 ${source.page} 页](${source.url}) |`);
        }
        lines.push("", "输入 `/web` 在网页回放同一组公司的财报证据。");
        pi.sendMessage({ customType: "fingraph-peers", content: lines.join("\n"), display: true }, { triggerTurn: false });
      } catch (error) {
        ctx.ui.notify(error instanceof Error ? error.message : "研究服务不可用。", "warning");
      }
    },
  });

  pi.registerCommand("peer-financials", {
    description: "按指定报告期的归母净利率比较历史同业",
    async handler(args, ctx) {
      const [asOf, period, ...parts] = args.trim().split(/\s+/);
      const { business, symbols } = peerArguments(parts);
      if (!/^\d{4}-\d{2}-\d{2}$/.test(asOf) || !/^\d{4}-(?:06-30|12-31)$/.test(period ?? "") || !business) {
        ctx.ui.notify("用法 /peer-financials 2026-09-02 2026-06-30 光模块 [逗号分隔的候选证券代码]", "warning");
        return;
      }
      if (!allowResearchDate(asOf, ctx)) return;
      try {
        const query = new URLSearchParams({ as_of: asOf, period_end: period, business });
        if (symbols) query.set("symbols", symbols);
        const response = await fetch(`${getWebUrl()}/api/stocks/peers/financials?${query}`, { signal: AbortSignal.timeout(8000) });
        const result = await response.json();
        if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "无法读取同业报表。");
        currentEvent = undefined;
        researchView = "peers";
        peerSelection = { date: result.as_of, business: result.business, symbols };
        const lines = [
          `### ${result.business} · ${result.period_end} 合并报表`,
          `研究日 ${result.as_of} · 过去五日 ${result.start_date} 至 ${result.end_date}`,
          "", "| 公司 | 归母净利率 | 五日涨跌 | 财报出处 |", "| --- | ---: | ---: | --- |",
        ];
        for (const row of result.ranked) {
          const { revenue, parent_net_profit: profit } = row.statement.values;
          const change = typeof row.five_day_change_pct === "number" ? `${row.five_day_change_pct.toFixed(2)}%` : "—";
          lines.push(`| ${row.name} | ${row.parent_margin_pct.toFixed(2)}% | ${change} | [业务 p${row.evidence.page}](${row.evidence.url}) · [营收 p${revenue.page}](${revenue.url}) · [归母净利 p${profit.page}](${profit.url}) |`);
        }
        if (!result.ranked.length) lines.push("", "该报告期暂无可比较的已披露数值。");
        if (result.without_financials.length) lines.push("", "本期数据暂缺 " + result.without_financials.map((row: { name: string }) => row.name).join("、"));
        if (result.without_evidence.length) lines.push("", "暂无业务证据 " + result.without_evidence.join("、"));
        pi.sendMessage({ customType: "fingraph-peer-financials", content: lines.join("\n"), display: true }, { triggerTurn: false });
      } catch (error) {
        ctx.ui.notify(error instanceof Error ? error.message : "研究服务不可用。", "warning");
      }
    },
  });

  pi.registerCommand("financials", {
    description: "查看指定日期已披露的合并财务报表和原表页码",
    async handler(args, ctx) {
      const [asOf, stock, extra] = args.trim().split(/\s+/);
      if (extra || !/^\d{4}-\d{2}-\d{2}$/.test(asOf) || !/^\d{6}\.(?:SH|SZ)$/i.test(stock ?? "")) {
        ctx.ui.notify("用法 /financials 2026-10-30 603893.SH", "warning");
        return;
      }
      if (!allowResearchDate(asOf, ctx)) return;
      const symbol = stock.toUpperCase();
      try {
        const query = new URLSearchParams({ as_of: asOf, periods: "1" });
        const response = await fetch(`${getWebUrl()}/api/finance/filings/${symbol}?${query}`, {
          signal: AbortSignal.timeout(8000),
        });
        const result = await response.json();
        if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "无法读取合并报表。");
        const filing = result.reports[0];
        if (!filing) {
          ctx.ui.notify(`截至 ${asOf}，${symbol} 暂无可用的合并报表。`, "info");
          return;
        }
        const lines = [
          `### ${symbol} · ${filing.title}`,
          `报告期末 ${filing.period_end} · 披露于 ${filing.available_at}`,
          "", "| 指标 | 金额（亿元） | 原表页码 |", "| --- | ---: | --- |",
        ];
        for (const row of filing.values) {
          lines.push(`| ${row.label} | ${(Number(row.amount_cny) / 1e8).toFixed(2)} | [第 ${row.page} 页](${row.url}) |`);
        }
        pi.sendMessage({ customType: "fingraph-financials", content: lines.join("\n"), display: true }, { triggerTurn: false });
      } catch (error) {
        ctx.ui.notify(error instanceof Error ? error.message : "研究服务不可用。", "warning");
      }
    },
  });

  if (offline) pi.on("input", async (event, ctx) => {
    const text = event.text.trim();
    if (/五[日天]|五个交易日|5个交易日|强弱预测|未来几天|哪些股票.*涨/.test(text)) {
      await showForecast(text.match(/\b\d{4}-\d{2}-\d{2}\b/)?.[0] ?? "latest", ctx);
    } else {
      ctx.ui.notify("输入 /forecast 查五日预测，/peers 查历史同业，或 /web 打开图表。", "info");
    }
    return { action: "handled" };
  });

  pi.on("tool_execution_end", async (event, ctx) => {
    if (event.isError) return;
    const forecastTool = ["mcp__fingraph__five_day_forecast", "mcp__fingraph__stock_outlook"].includes(event.toolName);
    if (!["mcp__fingraph__related_stocks", "mcp__fingraph__screen_stocks",
      "mcp__fingraph__analyze_portfolio", "mcp__fingraph__quant_research"].includes(event.toolName) && !forecastTool) return;
    for (const item of event.result?.content ?? []) {
      if (item.type !== "text") continue;
      try {
        const result = JSON.parse(item.text);
        if (forecastTool && Array.isArray(result.predictions) && result.as_of) {
          selectForecast(result);
          if (ctx.mode === "tui" && typeof result.comparison === "string") {
            const input = result.comparison.split("\n");
            const rows = input.slice(0, Math.min(result.predictions.length, 5) + 1);
            const columns = [16, 14, 18];
            const aligned = rows.map((row: string) => row.split(" | ").map((cell, index, cells) => (
              index < cells.length - 1 ? cell + " ".repeat(Math.max(2, columns[index] - visibleWidth(cell))) : cell
            )).join(""));
            ctx.ui.setWidget("fingraph-estimates", (_tui, theme) => ({
              invalidate() {},
              render(width) {
                return [theme.fg("accent", `${result.as_of} 五日模型估计`), ...aligned]
                  .map((line) => truncateToWidth(line, width));
              },
            }));
          }
          continue;
        }
        if (!result.found) continue;
        if (ctx.mode === "tui") ctx.ui.setWidget("fingraph-estimates", undefined);
        if (event.toolName === "mcp__fingraph__related_stocks" && typeof result.event?.id === "string") {
          currentEvent = result.event.id;
          researchView = undefined;
        } else if (event.toolName === "mcp__fingraph__screen_stocks" && typeof result.query === "string") {
          currentEvent = undefined;
          researchView = "desk";
          businessQuery = result.query;
          portfolioSymbols = undefined;
        } else if (event.toolName === "mcp__fingraph__analyze_portfolio" && Array.isArray(result.symbols)) {
          const symbols = result.symbols.filter((symbol: unknown) => typeof symbol === "string");
          if (symbols.length < 2 || symbols.length > 20) continue;
          currentEvent = undefined;
          researchView = "desk";
          businessQuery = undefined;
          portfolioSymbols = symbols;
        } else if (event.toolName === "mcp__fingraph__quant_research") {
          currentEvent = undefined;
          researchView = "quant";
        }
      } catch { /* Other MCP content does not change the research selection. */ }
    }
  });

  async function showResearchPage(rawArgs: string, ctx: ExtensionContext) {
    const arg = rawArgs.trim();
    if (arg && arg !== "--no-open") {
      ctx.ui.notify("仅支持 --no-open；网页地址由 FINGRAPH_WEB_URL 配置", "error");
      return;
    }

    let base: string;
    try {
      base = getWebUrl();
    } catch (error) {
      ctx.ui.notify(String(error instanceof Error ? error.message : error), "error");
      return;
    }

    try {
      const response = await fetch(`${base}/api/health`, {
        headers: { accept: "application/json" },
        signal: AbortSignal.timeout(3000),
      });
      if (!response.ok) {
        ctx.ui.notify(`研究服务返回 HTTP ${response.status}：${base}`, "warning");
        return;
      }

      try {
        const payload = (await response.json()) as { status?: string };
        if (payload.status !== "ok") throw new Error("研究服务尚未就绪");
      } catch {
        ctx.ui.notify(`研究服务未返回有效的健康状态：${base}`, "warning");
        return;
      }

      const target = new URL(base + "/app");
      if (currentEvent) target.searchParams.set("event", currentEvent);
      if (researchView) target.searchParams.set("view", researchView);
      if (researchView === "forecast" && forecastDate) {
        target.searchParams.set("date", forecastDate);
        if (forecastSymbols?.length) target.searchParams.set("symbols", forecastSymbols.join(","));
      }
      if (researchView === "peers" && peerSelection) {
        target.searchParams.set("date", peerSelection.date);
        target.searchParams.set("business", peerSelection.business);
        if (peerSelection.symbols) target.searchParams.set("symbols", peerSelection.symbols);
      }
      if (researchView === "desk" && businessQuery) target.searchParams.set("query", businessQuery);
      if (researchView === "desk" && portfolioSymbols) target.searchParams.set("symbols", portfolioSymbols.join(","));
      const targetUrl = target.toString();

      if (arg === "--no-open") {
        ctx.ui.notify(`研究服务正常：${targetUrl}（未打开网页）`, "info");
        return;
      }

      try {
        await open(targetUrl, { wait: false });
      } catch (error) {
        ctx.ui.notify(
          `无法打开网页：${String(error instanceof Error ? error.message : error)}`,
          "error",
        );
        return;
      }
      ctx.ui.notify(`已打开研究网页：${targetUrl}`, "info");
    } catch {
      ctx.ui.notify(
        `研究服务不可达：${base}\n请重新运行项目启动命令。`,
        "warning",
      );
    }
  }

  pi.registerCommand("web", {
    description: "检查研究服务并打开研究网页；--no-open 只检查",
    handler: showResearchPage,
  });
}
