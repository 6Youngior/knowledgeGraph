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
  let researchView: "desk" | "quant" | "forecast" | undefined;
  let businessQuery: string | undefined;
  let portfolioSymbols: string[] | undefined;
  let forecastDate: string | undefined;
  const offline = process.env.FINGRAPH_OFFLINE === "1";
  pi.on("session_start", async (_event: unknown, ctx: ExtensionContext) => {
    currentEvent = undefined;
    researchView = undefined;
    businessQuery = undefined;
    portfolioSymbols = undefined;
    forecastDate = undefined;
    if (ctx.mode !== "tui") return;
    ctx.ui.setHeader((_tui, theme) => buildHeader(theme, ctx));
    ctx.ui.setTitle(`${PRODUCT_NAME} · ${PRODUCT_DESCRIPTION}`);
    ctx.ui.setStatus("fingraph", offline ? "/forecast · /web" : "/forecast · /web · /model · /usage");
  });

  async function showForecast(date: string, ctx: ExtensionContext) {
    if (date !== "latest" && !/^\d{4}-\d{2}-\d{2}$/.test(date)) {
      ctx.ui.notify("用法 /forecast [YYYY-MM-DD]，省略日期则查询最近预测。", "warning");
      return;
    }
    try {
      const response = await fetch(`${getWebUrl()}/api/forecast/${date}`, { signal: AbortSignal.timeout(8000) });
      if (!response.ok) throw new Error(response.status === 404 ? "这一天没有可用的预测。" : `研究服务返回 HTTP ${response.status}`);
      const result = await response.json();
      if (!Array.isArray(result.predictions) || !result.predictions.length) throw new Error("暂无可用排序。");
      currentEvent = undefined;
      researchView = "forecast";
      forecastDate = result.as_of;
      const lines = [
        `### ${result.as_of} · AI 股票五日预测`,
        `行情覆盖至 ${result.market_as_of} · ${result.predictions.length} 只股票参与排序`,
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

  if (offline) pi.on("input", async (event, ctx) => {
    const text = event.text.trim();
    if (/五[日天]|五个交易日|5个交易日|强弱预测|未来几天|哪些股票.*涨/.test(text)) {
      await showForecast(text.match(/\b\d{4}-\d{2}-\d{2}\b/)?.[0] ?? "latest", ctx);
    } else {
      ctx.ui.notify("本地研究模式支持五日预测。输入 /forecast [日期] 查询，/web 打开图表。", "info");
    }
    return { action: "handled" };
  });

  pi.on("tool_execution_end", async event => {
    if (event.isError) return;
    if (!["mcp__fingraph__related_stocks", "mcp__fingraph__screen_stocks",
      "mcp__fingraph__analyze_portfolio", "mcp__fingraph__quant_research", "mcp__fingraph__five_day_forecast"].includes(event.toolName)) return;
    for (const item of event.result?.content ?? []) {
      if (item.type !== "text") continue;
      try {
        const result = JSON.parse(item.text);
        if (event.toolName === "mcp__fingraph__five_day_forecast" && Array.isArray(result.predictions) && result.as_of) {
          currentEvent = undefined;
          researchView = "forecast";
          forecastDate = result.as_of;
          continue;
        }
        if (!result.found) continue;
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

  pi.registerCommand("web", {
    description: "检查研究服务并打开研究网页；--no-open 只检查",
    handler: async (rawArgs: string, ctx: ExtensionContext) => {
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

        const target = new URL(base);
        if (currentEvent) target.searchParams.set("event", currentEvent);
        if (researchView) target.searchParams.set("view", researchView);
        if (researchView === "forecast" && forecastDate) target.searchParams.set("date", forecastDate);
        if (researchView === "desk" && businessQuery) target.searchParams.set("query", businessQuery);
        if (researchView === "desk" && portfolioSymbols) target.searchParams.set("symbols", portfolioSymbols.join(","));
        const targetUrl = currentEvent || researchView ? target.toString() : base;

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
    },
  });
}
