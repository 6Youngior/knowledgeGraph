#!/usr/bin/env node
import { existsSync, mkdirSync, writeFileSync } from 'node:fs';
import { spawn } from 'node:child_process';
import { dirname, resolve, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { PRODUCT_NAME } from '../src/branding.mjs';
import { prepareBrandPackage } from '../src/brand-package.mjs';

const packageRoot = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const root = resolve(packageRoot, '../..');
const demo = process.argv.includes('--demo');
const offline = demo || process.argv.includes('--offline');
const args = process.argv.slice(2).filter(arg => arg !== '--offline' && arg !== '--demo');
const demoDate = demo ? '2026-01-06' : undefined;
const [nodeMajor, nodeMinor] = process.versions.node.split('.').map(Number);
if (nodeMajor < 22 || (nodeMajor === 22 && nodeMinor < 19)) {
  console.error(`${PRODUCT_NAME} 需要 Node.js 22.19 或更新版本。`);
  process.exit(2);
}

if (args.includes('--help') || args.includes('-h')) {
  console.log('FinGragh Agent\n\n配置模型 API：复制 .env.example 为 .env，填写服务商、模型和密钥。\n检查 API 配置：.\\fingraph.cmd -Check\n历史对话：.\\fingraph.cmd -AsOf 2026-08-24\n离线演示：.\\fingraph.cmd -Demo\n首次安装并演示：.\\fingraph.cmd -Setup -Demo\n\n/forecast 五日预测 · /compare 同行预测与量价基线 · /peers 历史同业 · /financials 合并报表\n/peer-financials 同业财务比较 · /web 打开研究页');
  process.exit(0);
}
if (!offline && existsSync(join(root, '.env'))) process.loadEnvFile(join(root, '.env'));
const provider = process.env.LLM_PROVIDER || 'opencode-go';
const model = process.env.LLM_MODEL || (provider === 'opencode-go' ? 'deepseek-v4.1-flash' : '');
const apiKey = process.env.LLM_API_KEY?.trim();
const python = process.env.FINGRAPH_PYTHON || join(root, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
const piCli = join(packageRoot, 'node_modules', '@earendil-works', 'pi-coding-agent', 'dist', 'bundle', 'cli.js');
const today = new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' });
const requestedDate = process.env.FINGRAPH_AS_OF?.trim();
const asOf = demoDate || requestedDate || today;
const searchEnabled = !offline && !requestedDate && (process.env.FINGRAPH_OFFLINE ?? '0') === '0'
  && process.env.FINGRAPH_WEB_SEARCH === 'open-websearch';
const port = Number(process.env.FINGRAPH_PORT || 8017);
function modelLimits() {
  const limits = {};
  for (const [key, name] of [['contextWindow','FINGRAPH_MODEL_CONTEXT_WINDOW'], ['maxTokens','FINGRAPH_MODEL_MAX_OUTPUT_TOKENS']]) {
    const raw = process.env[name]?.trim();
    if (!raw) continue;
    if (!/^[0-9]+$/.test(raw) || !Number.isSafeInteger(Number(raw)) || Number(raw) <= 0) {
      console.error(`请将 ${name} 设置为模型服务公布的正整数，或将其留空。`);
      process.exit(2);
    }
    limits[key] = Number(raw);
  }
  return limits;
}

if (!existsSync(piCli) || !existsSync(python)) {
  console.error('项目依赖尚未安装，请运行 .\\fingraph.ps1 -Setup。');
  process.exit(2);
}
const parsedDate = Date.parse(`${asOf}T00:00:00Z`);
if (!/^\d{4}-\d{2}-\d{2}$/.test(asOf) || !Number.isFinite(parsedDate)
    || new Date(parsedDate).toISOString().slice(0, 10) !== asOf || asOf > today) {
  console.error('研究日期须为今天或之前的有效日期，格式 YYYY-MM-DD。');
  process.exit(2);
}

let modelProvider;
if (!offline) {
  if (!apiKey) {
    console.error('对话需要模型 API。请复制 .env.example 为 .env，并填写 LLM_API_KEY。');
    process.exit(2);
  }
  if (!model || !['opencode-go', 'openai-compatible'].includes(provider)) {
    console.error('请核对 .env 的 LLM_PROVIDER 和 LLM_MODEL。');
    process.exit(2);
  }
  const limits = modelLimits();
  if (provider === 'opencode-go') {
    modelProvider = { modelOverrides: { [model]: { ...limits, samplingParams: { thinking: { type: 'disabled' } } } } };
  } else {
    const baseUrl = URL.parse(process.env.LLM_BASE_URL || '');
    if (!baseUrl || !['http:', 'https:'].includes(baseUrl.protocol) || baseUrl.username || baseUrl.password) {
      console.error('请在 LLM_BASE_URL 中配置 OpenAI 兼容接口地址。');
      process.exit(2);
    }
    modelProvider = { baseUrl: baseUrl.href.replace(/\/$/, ''), api: 'openai-completions', apiKey: '$LLM_API_KEY',
      models: [{ id: model, ...limits }] };
  }
}

const profileName = demo ? 'agent-demo' : offline ? 'agent-offline' : 'agent';
const profile = join(root, '.fingraph', requestedDate && !demo ? `${profileName}-${asOf}` : profileName);
mkdirSync(profile, { recursive: true });
const brandPackage = prepareBrandPackage(dirname(dirname(dirname(piCli))), profile);
writeFileSync(join(profile, 'settings.json'), JSON.stringify({
  ...(!offline ? { defaultProvider: provider, defaultModel: model } : {}), defaultThinkingLevel: 'off',
  retry: { enabled: false }, defaultTools: [], quietStartup: true,
  theme: 'fingraph-gold', hideThinkingBlock: true,
}, null, 2));
if (!offline) writeFileSync(join(profile, 'models.json'), JSON.stringify({ providers: { [provider]: modelProvider } }, null, 2));
writeFileSync(join(profile, 'mcp.json'), JSON.stringify({
  mcpServers: { fingraph: {
    command: python, args: [join(root, 'code', 'mcp_server.py')], cwd: root,
    env: {
      FINGRAPH_AS_OF: asOf,
      FINGRAPH_PINNED_AS_OF: requestedDate || demo ? '1' : '0',
      FINGRAPH_OFFLINE: offline ? '1' : '0',
      FINGRAPH_WEB_SEARCH: searchEnabled ? 'open-websearch' : 'off',
    }, exposure: 'direct',
  } }, autoEnableCodemode: false,
}, null, 2));

if (args.includes('--check')) {
  console.log(JSON.stringify({
    project: PRODUCT_NAME, model: offline ? '本地研究工具' : model, modelConfigured: !offline, ...(offline ? {} : { provider }),
    profile, dependency: piCli, python,
    web: demo ? '启动时分配本地端口' : `http://127.0.0.1:${port}`, asOf, demoDate,
    publicSearch: searchEnabled ? '已配置，尚未检查本机 Open WebSearch；仅限交互式逐次确认' : '关闭',
    note: '配置检查不产生模型调用。',
  }, null, 2));
  process.exit(0);
}

const env = {
  ...process.env,
  ...(!offline ? { LLM_API_KEY: apiKey } : {}),
  ...(!offline && provider === 'opencode-go' ? { OPENCODE_API_KEY: apiKey } : {}),
  PI_CODING_AGENT_DIR: profile,
  PI_CODING_AGENT_SESSION_DIR: join(profile, 'sessions'),
  PI_PACKAGE_DIR: brandPackage,
  [`${PRODUCT_NAME.toUpperCase()}_CODING_AGENT_DIR`]: profile,
  [`${PRODUCT_NAME.toUpperCase()}_CODING_AGENT_SESSION_DIR`]: join(profile, 'sessions'),
  // FinGraph doesn't use coding tools or fd; skip optional catalog/tool downloads.
  FINGRAPH_WEB_SEARCH: searchEnabled ? 'open-websearch' : 'off',
  PI_OFFLINE: '1',
  FINGRAPH_AS_OF: asOf,
  FINGRAPH_PINNED_AS_OF: requestedDate || demo ? '1' : '0',
  FINGRAPH_DEMO_DATE: demoDate ?? '',
  FINGRAPH_WEB_URL: `http://127.0.0.1:${port}`,
  FINGRAPH_PYTHON: python,
};
if (offline) {
  env.FINGRAPH_OFFLINE = '1';
  delete env.LLM_API_KEY;
  delete env.OPENCODE_API_KEY;
} else {
  delete env.FINGRAPH_OFFLINE;
}
const child = spawn(process.execPath, [
  piCli, '--no-extensions', '--no-skills', '--no-context-files', '--no-prompt-templates', '--no-themes',
  '--theme', join(packageRoot, 'themes', 'fingraph-gold.json'), '--use-theme', 'fingraph-gold',
  '-e', 'builtin:mcp',
  '-e', join(packageRoot, 'extensions', 'fingraph.ts'),
  '--tools', 'mcp__fingraph__*',
  ...(!offline ? ['-e', join(packageRoot, 'extensions', 'usage.mjs'), '--model', `${provider}/${model}`, '--thinking', 'off',
    '--append-system-prompt', `本会话研究截止日为 ${asOf}（北京时间）。使用工具取得实际行情日，查询只可使用截止日之前及当日的资料。`] : []),
  '--system-prompt', join(packageRoot, 'config', 'research.md'),
  ...(demo ? ['--no-session'] : []),
  ...args,
], { cwd: root, env, stdio: 'inherit' });
child.on('error', error => { console.error(`${PRODUCT_NAME} 启动失败：${error.message}`); process.exit(1); });
child.on('exit', code => process.exit(code ?? 1));
