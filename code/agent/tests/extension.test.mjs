import assert from "node:assert/strict";
import http from "node:http";
import { once } from "node:events";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { test } from "node:test";
import { createJiti } from "jiti";
import { visibleWidth } from "@earendil-works/pi-tui";
import { WORDMARK_GAP } from "../src/branding.mjs";

const here = dirname(fileURLToPath(import.meta.url));
const extensionPath = resolve(here, "..", "extensions", "fingraph.ts");
const stubPath = join(here, "fixtures", "open.mjs");
const jiti = createJiti(import.meta.url, { alias: { open: stubPath } });
const extension = await jiti.import(extensionPath);
const openModule = await jiti.import(stubPath);

const health = { mode: "ok" };
const server = http.createServer((req, res) => {
  if (req.url === "/api/forecast/2026-10-19") {
    res.writeHead(200, { "content-type": "application/json" });
    res.end(JSON.stringify({ as_of: "2026-10-19", horizon: 5, predictions: [
      { symbol: "603019.SH", forecast_pct: [1, 2, 3, 4, 1.07] },
      { symbol: "300499.SZ", forecast_pct: [1, 2, 3, 4, 2.32], price_volume_forecast_pct: [0, 0, 0, 0, 2.64] },
      { symbol: "000001.SZ", forecast_pct: [1, 2, 3, 4, 99] },
    ] }));
    return;
  }
  if (req.url === "/api/forecast/dates") {
    res.writeHead(200, { "content-type": "application/json" });
    res.end(JSON.stringify({ dates: ["2026-01-06", "2026-11-12"] }));
    return;
  }
  if (req.url === "/api/forecast/2026-01-06") {
    res.writeHead(200, { "content-type": "application/json" });
    res.end(JSON.stringify({
      as_of: "2026-01-06", market_as_of: "2026-11-12", model: "测试模型",
      predictions: [{ rank: 1, name: "华天科技", symbol: "002185.SZ", forecast_pct: [3.54] }],
    }));
    return;
  }
  if (req.url.startsWith("/api/stocks/peers?")) {
    const query = new URL(req.url, "http://localhost").searchParams;
    if (query.get("as_of") === "2026-10-19") {
      const business = query.get("business");
      const evidence = { available_at: business === "未来披露" ? "2026-10-20" : "2026-08-22",
        title: "半年报", url: "https://example.test/filing.pdf#page=8", page: 8 };
      res.writeHead(200, { "content-type": "application/json" });
      res.end(JSON.stringify({ business, as_of: "2026-10-19", end_date: "2026-10-19",
        candidate_count: 4, without_evidence: ["000001.SZ"], ranked: [
          { name: "中科曙光", symbol: "603019.SH", five_day_change_pct: 5, evidence },
          { name: "高澜股份", symbol: "300499.SZ", five_day_change_pct: -3, evidence },
          { name: "无预测", symbol: "000002.SZ", five_day_change_pct: 7, evidence },
        ] }));
      return;
    }
    const candidates = query.get("symbols")?.split(",") ?? ["300570.SZ"];
    res.writeHead(200, { "content-type": "application/json" });
    res.end(JSON.stringify({ as_of: query.get("as_of"), business: query.get("business"), candidate_count: candidates.length,
      start_date: "2023-06-21", end_date: "2023-06-30", ranked: [{
        name: "太辰光", symbol: candidates[0], five_day_change_pct: -4.255,
        evidence: { title: "2022年半年度报告", page: 9, url: "https://example.test/filing.pdf#page=9" },
      }],
    }));
    return;
  }
  if (req.url.startsWith("/api/stocks/peers/financials?")) {
    const query = new URL(req.url, "http://localhost").searchParams;
    const evidence = { page: 9, url: "https://example.test/filing.pdf#page=9" };
    res.writeHead(200, { "content-type": "application/json" });
    res.end(JSON.stringify({ as_of: query.get("as_of"), period_end: query.get("period_end"),
      business: query.get("business"), start_date: "2026-08-17", end_date: "2026-08-24",
      ranked: [{ name: "华天科技", parent_margin_pct: 7.7387, five_day_change_pct: 2.87, evidence,
        statement: { values: { revenue: evidence, parent_net_profit: evidence } } }],
      without_financials: [{ name: "通富微电" }], without_evidence: ["688008.SH"],
    }));
    return;
  }
  if (req.url !== "/api/health") {
    res.writeHead(404, { "content-type": "application/json" });
    res.end(JSON.stringify({ detail: "not found" }));
    return;
  }
  if (health.mode === "error") {
    res.writeHead(503, { "content-type": "application/json" });
    res.end(JSON.stringify({ detail: "service unavailable" }));
    return;
  }
  res.writeHead(200, { "content-type": "application/json" });
  res.end(JSON.stringify({ status: "ok", llm_available: false }));
});
server.listen(0, "127.0.0.1");
await once(server, "listening");
const base = `http://127.0.0.1:${server.address().port}`;

let state;
let ctx;
let notices;

process.env.FINGRAPH_AS_OF = "2026-11-11";

function makeContext() {
  state = { commands: {}, tools: [], events: {}, ui: {}, messages: [] };
  notices = [];
  const pi = {
    on(event, handler) { (state.events[event] ??= []).push(handler); },
    registerCommand(name, definition) { state.commands[name] = definition; },
    registerTool(definition) { state.tools.push(definition.name); },
    sendMessage(message, options) { state.messages.push({ message, options }); },
  };
  extension.default(pi);
  ctx = {
    mode: "tui",
    cwd: process.cwd(),
    model: { name: "DeepSeek V4.1 Flash" },
    ui: {
      notify(message, type) { notices.push({ message, type }); },
      setHeader(factory) { state.ui.headerFactory = factory; },
      setTitle(title) { state.ui.title = title; },
      setStatus(key, text) { state.ui.status = { key, text }; },
      setWidget(key, widget) { state.ui[key] = widget; },
    },
  };
  return pi;
}

async function startSession(reason = "startup") {
  assert.ok(state.events.session_start?.[0], "session_start handler missing");
  await state.events.session_start[0]({ reason }, ctx);
}

test.after(() => {
  server.close();
});

test("brand header and command surface", async () => {
  makeContext();
  await startSession();
  const header = state.ui.headerFactory({}, { fg: (_color, text) => text }).render(120).join("\n");
  assert.match(header, /FinGragh Agent/);
  assert.match(header, /0\.2\.0/);
  assert.match(header, /金融知识图谱智能体/);
  assert.match(header, /DeepSeek V4\.1 Flash/);
  assert.match(header, /2026-11-11/);
  assert.match(header, /\/web/);
  assert.match(header, /\/model/);
  assert.match(header, /\/usage/);
  assert.doesNotMatch(header, /1\.5\.2/);
  assert.deepEqual(Object.keys(state.commands), ["forecast", "compare", "peers", "peer-financials", "financials", "web"]);
  assert.ok(!state.commands.help);
  assert.ok(!state.commands.usage);
  assert.ok(!state.commands.time);
  assert.deepEqual(state.tools, []);
  assert.equal(state.ui.title, "FinGragh Agent · 金融知识图谱智能体");
});

test("/compare joins by ticker, filters missing evidence and opens the matching workbench", async () => {
  makeContext();
  process.env.FINGRAPH_WEB_URL = base;
  await state.commands.compare.handler("2026-10-19 液冷设备与系统", ctx);
  assert.equal(state.messages[0].options.triggerTurn, false);
  const report = state.messages[0].message.content;
  assert.match(report, /2\/4 家可比较/);
  assert.match(report, /高澜股份.*-3.00%.*\+2.32%.*\+2.64%.*-0.32.*第 8 页/);
  assert.match(report, /中科曙光.*\+1.07%.*—.*—/);
  assert.match(report, /暂无该业务证据：000001.SZ/);
  assert.match(report, /缺少第五日预测：000002.SZ/);
  assert.doesNotMatch(report, /99.00%/);
  await state.commands.web.handler("", ctx);
  const url = new URL(openModule.calls.at(-1).url);
  assert.equal(url.pathname, "/app");
  assert.equal(url.searchParams.get("date"), "2026-10-19");
  assert.equal(url.searchParams.get("symbols"), "300499.SZ,603019.SH");
});

test("/compare refuses late evidence, missing peers and dates past the session cutoff", async () => {
  makeContext();
  process.env.FINGRAPH_WEB_URL = base;
  await state.commands.compare.handler("2026-10-19 未来披露", ctx);
  assert.match(notices.at(-1).message, /可用日期/);
  await state.commands.compare.handler("2026-10-19 液冷设备与系统 300499.SZ,000001.SZ", ctx);
  assert.match(notices.at(-1).message, /不足两家/);
  await state.commands.compare.handler("2026-11-12 液冷设备与系统", ctx);
  assert.match(notices.at(-1).message, /只查截至/);
  assert.equal(state.messages.length, 0);
});

test("/peers renders evidence and opens the same cohort and date without a model turn", async () => {
  makeContext();
  process.env.FINGRAPH_WEB_URL = base;
  openModule.calls.length = 0;
  await state.commands.peers.handler("2023-06-30 光模块 300570.SZ,300308.SZ", ctx);
  assert.equal(state.messages[0].options.triggerTurn, false);
  assert.match(state.messages[0].message.content, /图谱有证据 1\/2 家/);
  assert.match(state.messages[0].message.content, /2023-06-21 至 2023-06-30/);
  assert.match(state.messages[0].message.content, /太辰光 \(300570\.SZ\).*第 9 页/);
  await state.commands.web.handler("", ctx);
  const handoff = new URL(openModule.calls[0].url).searchParams;
  assert.equal(handoff.get("view"), "peers");
  assert.equal(handoff.get("date"), "2023-06-30");
  assert.equal(handoff.get("business"), "光模块");
  assert.equal(handoff.get("symbols"), "300570.SZ,300308.SZ");
});

test("/peer-financials compares exactly one period and retains missing peers", async () => {
  makeContext();
  process.env.FINGRAPH_WEB_URL = base;
  await state.commands["peer-financials"].handler("2026-08-24 2026-06-30 芯片封装与测试 002185.SZ,002156.SZ,688008.SH", ctx);
  assert.equal(state.messages[0].options.triggerTurn, false);
  const output = state.messages[0].message.content;
  assert.match(output, /2026-06-30 合并报表/);
  assert.match(output, /华天科技.+7\.74%/);
  assert.match(output, /本期数据暂缺 通富微电/);
  assert.match(output, /暂无业务证据 688008\.SH/);
});

test("offline demo opens the same forecast shown in the terminal only at startup", async () => {
  process.env.FINGRAPH_OFFLINE = "1";
  process.env.FINGRAPH_DEMO_DATE = "2026-01-06";
  process.env.FINGRAPH_WEB_URL = base;
  openModule.calls.length = 0;
  try {
    makeContext();
    await startSession();
    assert.equal(state.messages[0].options.triggerTurn, false);
    assert.match(state.messages[0].message.content, /2026-01-06.+五日预测/);
    assert.match(state.messages[0].message.content, /华天科技.+\+3\.54%/);
    const [launch] = openModule.calls;
    const url = new URL(launch.url);
    assert.equal(url.pathname, "/app");
    assert.equal(url.searchParams.get("view"), "forecast");
    assert.equal(url.searchParams.get("date"), "2026-01-06");
    await startSession("reload");
    assert.equal(openModule.calls.length, 1);
    assert.equal(state.messages.length, 1);
  } finally {
    delete process.env.FINGRAPH_OFFLINE;
    delete process.env.FINGRAPH_DEMO_DATE;
  }
});

test("pixel header survives terminal resizing and long model names", () => {
  const theme = { fg: (_color, text) => `\x1b[36m${text}\x1b[0m` };
  const header = extension.buildHeader(theme, { model: { name: "很长的模型名称".repeat(30) } });
  for (const width of [1, 12, 24, 40, 60, 80, 100, 160]) {
    const lines = header.render(width);
    assert.ok(lines.every(line => visibleWidth(line) <= width), `overflow at ${width} columns`);
    if (width >= 24) assert.ok(lines.some(line => line.includes("█")), `no pixel logo at ${width}`);
  }
  assert.match(header.render(80).join("\n"), /FinGragh Agent/);
  // At 80 columns both words fit with a word gap wider than letter spacing.
  const plain = extension.buildHeader({ fg: (_color, text) => text }, {});
  const pixels = plain.render(80).filter(line => line.includes("█"));
  assert.equal(pixels.length, 7);
  assert.equal(WORDMARK_GAP.length, 4);
  assert.ok(pixels.every(line => line.slice(47, 51) === WORDMARK_GAP));
});

test("a dated terminal session keeps slash-command queries within its cutoff", async () => {
  process.env.FINGRAPH_PINNED_AS_OF = "1";
  process.env.FINGRAPH_WEB_URL = base;
  try {
    makeContext();
    await state.commands.forecast.handler("2026-11-12", ctx);
    assert.match(notices.at(-1).message, /只查截至 2026-11-11/);
    assert.equal(state.messages.length, 0);
    await state.commands.forecast.handler("", ctx);
    assert.match(state.messages[0].message.content, /2026-01-06/);
    await state.commands.peers.handler("2026-11-12 光模块", ctx);
    assert.match(notices.at(-1).message, /只查截至 2026-11-11/);
    assert.equal(state.messages.length, 1);
  } finally {
    delete process.env.FINGRAPH_PINNED_AS_OF;
  }
});

test("/web --no-open checks health without opening", async () => {
  makeContext();
  process.env.FINGRAPH_WEB_URL = base;
  process.env.FINGRAPH_AS_OF = "2026-11-11";
  openModule.calls.length = 0;
  await state.commands.web.handler("--no-open", ctx);
  assert.equal(notices.at(-1).type, "info");
  assert.match(notices.at(-1).message, /研究服务正常/);
  assert.equal(openModule.calls.length, 0);
});

test("/web opens the configured URL with wait:false", async () => {
  makeContext();
  process.env.FINGRAPH_WEB_URL = base;
  openModule.calls.length = 0;
  await state.commands.web.handler("", ctx);
  assert.equal(notices.at(-1).type, "info");
  assert.match(notices.at(-1).message, /已打开研究网页/);
  assert.deepEqual(openModule.calls, [{ url: base + "/app", options: { wait: false } }]);
});

test("/web opens the event returned by the latest successful graph query", async () => {
  makeContext();
  process.env.FINGRAPH_WEB_URL = base;
  openModule.calls.length = 0;
  await state.events.tool_execution_end[0]({
    toolName: "mcp__fingraph__related_stocks", isError: false,
    result: { content: [{ type: "text", text: JSON.stringify({ found: true, event: { id: "event:glm5-release" } }) }] },
  }, ctx);
  await state.commands.web.handler("", ctx);
  assert.equal(new URL(openModule.calls[0].url).searchParams.get("event"), "event:glm5-release");
});

test("health failure is reported", async () => {
  makeContext();
  process.env.FINGRAPH_WEB_URL = base;
  health.mode = "error";
  openModule.calls.length = 0;
  await state.commands.web.handler("--no-open", ctx);
  health.mode = "ok";
  assert.equal(notices.at(-1).type, "warning");
  assert.match(notices.at(-1).message, /HTTP 503/);
  assert.equal(openModule.calls.length, 0);
});

test("/web follows the last business search and portfolio selection", async () => {
  makeContext();
  process.env.FINGRAPH_WEB_URL = base;
  openModule.calls.length = 0;
  const deliver = (name, value) => state.events.tool_execution_end[0]({
    toolName: `mcp__fingraph__${name}`, isError: false,
    result: { content: [{ type: "text", text: JSON.stringify(value) }] },
  }, ctx);
  await deliver('screen_stocks', { found: true, query: '光模块' });
  await state.commands.web.handler('', ctx);
  let url = new URL(openModule.calls.at(-1).url);
  assert.equal(url.searchParams.get('view'), 'desk');
  assert.equal(url.searchParams.get('query'), '光模块');
  await deliver('analyze_portfolio', { found: true, symbols: ['300308.SZ', '300502.SZ'] });
  await state.commands.web.handler('', ctx);
  url = new URL(openModule.calls.at(-1).url);
  assert.equal(url.searchParams.get('symbols'), '300308.SZ,300502.SZ');
  assert.equal(url.searchParams.has('query'), false);
  await deliver('quant_research', { found: true });
  await state.commands.web.handler('', ctx);
  url = new URL(openModule.calls.at(-1).url);
  assert.equal(url.searchParams.get('view'), 'quant');
  assert.equal(url.searchParams.has('symbols'), false);
});

test("/web opens the date and stocks from the agent's forecast tool", async () => {
  makeContext();
  process.env.FINGRAPH_WEB_URL = base;
  openModule.calls.length = 0;
  const deliver = (value) => state.events.tool_execution_end[0]({
    toolName: "mcp__fingraph__five_day_forecast", isError: false,
    result: { content: [{ type: "text", text: JSON.stringify(value) }] },
  }, ctx);
  await deliver({ as_of: "2026-08-24", predictions: [{}, {}], requested_symbols: ["300394.SZ", "300502.SZ"],
    comparison: "公司 | 图谱同行和量价 | 仅量价\n天孚通信 | +2.26% | +3.05%\n新易盛 | +0.58% | +0.40%" });
  const widget = state.ui["fingraph-estimates"]({}, { fg: (_color, text) => text });
  assert.match(widget.render(85).join("\n"), /天孚通信.*\+2\.26%.*\+3\.05%/);
  await state.commands.web.handler("", ctx);
  const params = new URL(openModule.calls.at(-1).url).searchParams;
  assert.equal(params.get("view"), "forecast");
  assert.equal(params.get("date"), "2026-08-24");
  assert.equal(params.get("symbols"), "300394.SZ,300502.SZ");
  await deliver({ as_of: "2026-08-25", predictions: [] });
  await state.commands.web.handler("", ctx);
  assert.equal(new URL(openModule.calls.at(-1).url).searchParams.has("symbols"), false);
});

test("URL and argument validation", async () => {
  makeContext();
  process.env.FINGRAPH_WEB_URL = "file:///tmp/page.html";
  await state.commands.web.handler("--no-open", ctx);
  assert.equal(notices.at(-1).type, "error");
  assert.match(notices.at(-1).message, /http/);

  process.env.FINGRAPH_WEB_URL = base;
  await state.commands.web.handler("--url https://example.com", ctx);
  assert.equal(notices.at(-1).type, "error");
  assert.match(notices.at(-1).message, /--no-open/);

  delete process.env.FINGRAPH_WEB_URL;
  await state.commands.web.handler("--no-open", ctx);
  assert.equal(notices.at(-1).type, "error");
  assert.match(notices.at(-1).message, /FINGRAPH_WEB_URL/);
});

test("public search requires exact interactive approval; historical work blocks the rest of the session", async () => {
  const today = new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Shanghai" });
  const previous = { ...process.env };
  try {
    process.env.FINGRAPH_WEB_SEARCH = "open-websearch";
    process.env.FINGRAPH_AS_OF = today;
    process.env.FINGRAPH_PINNED_AS_OF = "0";
    makeContext();
    await startSession();
    const gate = state.events.tool_call[0];
    const call = { toolName: "mcp__fingraph__web_search", input: { as_of: today, query: "海光信息 最新 公告" } };
    let prompts = 0;
    ctx.ui.confirm = async (title, text) => {
      assert.match(title, /Bing/);
      assert.ok(text.includes(today) && text.includes(call.input.query));
      return ++prompts === 1;
    };
    assert.equal(await gate(call, ctx), undefined);
    assert.equal((await gate(call, ctx)).block, true);
    assert.equal((await gate(call, { ...ctx, mode: "print" })).block, true);
    process.env.FINGRAPH_PINNED_AS_OF = "1";
    assert.equal((await gate(call, ctx)).block, true);
    process.env.FINGRAPH_PINNED_AS_OF = "0";
    assert.equal((await gate({ ...call, input: { ...call.input, as_of: "2020-01-01" } }, ctx)).block, true);
    await gate({ toolName: "mcp__fingraph__historical_business_context", input: { as_of: "2020-01-01" } }, ctx);
    assert.equal((await gate(call, ctx)).block, true);
    assert.equal(prompts, 2);
  } finally {
    for (const key of ["FINGRAPH_AS_OF", "FINGRAPH_WEB_SEARCH", "FINGRAPH_PINNED_AS_OF"]) {
      if (previous[key] == null) delete process.env[key];
      else process.env[key] = previous[key];
    }
  }
});

test("Today RPC leaves the per-turn allowance to MCP and never opens a terminal confirmation", async () => {
  const today = new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Shanghai" });
  const query = "海光信息 最新 公告";
  const env = { FINGRAPH_WEB_RPC: "1", FINGRAPH_WEB_SEARCH: "open-websearch", FINGRAPH_AS_OF: today,
    FINGRAPH_PINNED_AS_OF: "0", FINGRAPH_SEARCH_TURN_FILE: "test-marker", FINGRAPH_OFFLINE: "0", FINGRAPH_DEMO_DATE: "" };
  const before = { ...process.env };
  try {
    Object.assign(process.env, env);
    makeContext();
    await startSession();
    const gate = state.events.tool_call[0];
    const rpc = { ...ctx, mode: "rpc" };
    const request = { toolName: "mcp__fingraph__web_search", input: { as_of: today, query } };
    let confirmations = 0;
    ctx.ui.confirm = async () => { confirmations++; return false; };
    assert.equal((await gate({ ...request, input: { as_of: "2020-01-01", query } }, rpc)).block, true);
    assert.equal((await gate({ ...request, input: { as_of: today, query: "https://example.invalid/a" } }, rpc)).block, true);
    assert.equal((await gate(request, { ...ctx, mode: "print" })).block, true);
    assert.equal(await gate(request, rpc), undefined);
    assert.equal(await gate({ ...request, input: { as_of: today, query: "海光信息 新闻" } }, rpc), undefined);
    assert.equal(confirmations, 0);
    delete process.env.FINGRAPH_SEARCH_TURN_FILE;
    assert.equal((await gate(request, rpc)).block, true);
  } finally {
    for (const key of Object.keys(env)) {
      if (before[key] == null) delete process.env[key];
      else process.env[key] = before[key];
    }
  }
});
