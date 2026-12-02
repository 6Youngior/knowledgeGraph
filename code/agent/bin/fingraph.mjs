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
  console.log('FinGragh Agent\n\n离线演示：.\\fingraph.cmd -Demo\n首次安装并演示：.\\fingraph.cmd -Setup -Demo\n检查配置：.\\fingraph.cmd -Check -Offline\n\n/forecast 五日预测 · /peers 历史同业 · /financials 合并报表\n/peer-financials 同业财务比较 · /web 打开研究页');
  process.exit(0);
}
if (!offline && existsSync(join(root, '.env'))) process.loadEnvFile(join(root, '.env'));
const model = process.env.LLM_MODEL || 'deepseek-v4.1-flash';
const apiKey = process.env.LLM_API_KEY;
const python = process.env.FINGRAPH_PYTHON || join(root, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
const piCli = join(packageRoot, 'node_modules', '@earendil-works', 'pi-coding-agent', 'dist', 'bundle', 'cli.js');
const profile = join(root, '.fingraph', demo ? 'agent-demo' : offline ? 'agent-offline' : 'agent');
const asOf = demoDate ?? new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' });
const port = Number(process.env.FINGRAPH_PORT || 8017);
const maxTokens = Math.max(128, Math.min(Number(process.env.LLM_MAX_OUTPUT_TOKENS || 1024), 4096));

if (!existsSync(piCli) || !existsSync(python)) {
  console.error('项目依赖尚未安装，请运行 .\\fingraph.ps1 -Setup。');
  process.exit(2);
}
if (!offline && !apiKey) {
  console.error('请复制 .env.example 为 .env，填写模型接口和密钥后启动。');
  process.exit(2);
}

mkdirSync(profile, { recursive: true });
const brandPackage = prepareBrandPackage(dirname(dirname(dirname(piCli))), profile);
writeFileSync(join(profile, 'settings.json'), JSON.stringify({
  ...(!offline ? { defaultProvider: 'opencode-go', defaultModel: model } : {}), defaultThinkingLevel: 'off',
  retry: { enabled: false }, defaultTools: [], quietStartup: true,
  theme: 'fingraph-gold',
}, null, 2));
if (!offline) writeFileSync(join(profile, 'models.json'), JSON.stringify({ providers: {
  'opencode-go': { modelOverrides: { [model]: {
    maxTokens, contextWindow: 32768, samplingParams: { thinking: { type: 'disabled' } },
  } } },
} }, null, 2));
writeFileSync(join(profile, 'mcp.json'), JSON.stringify({
  mcpServers: { fingraph: {
    command: python, args: [join(root, 'code', 'mcp_server.py')], cwd: root,
    env: { FINGRAPH_AS_OF: asOf }, exposure: 'direct',
  } }, autoEnableCodemode: false,
}, null, 2));

if (args.includes('--check')) {
  console.log(JSON.stringify({
    project: PRODUCT_NAME, model: offline ? '本地研究工具' : model, modelConfigured: !offline && Boolean(apiKey),
    profile, dependency: piCli, python,
    web: demo ? '启动时分配本地端口' : `http://127.0.0.1:${port}`, asOf, demoDate,
    note: '配置检查不产生模型调用。',
  }, null, 2));
  process.exit(0);
}

const env = {
  ...process.env,
  ...(!offline ? { OPENCODE_API_KEY: apiKey } : {}),
  PI_CODING_AGENT_DIR: profile,
  PI_CODING_AGENT_SESSION_DIR: join(profile, 'sessions'),
  PI_PACKAGE_DIR: brandPackage,
  [`${PRODUCT_NAME.toUpperCase()}_CODING_AGENT_DIR`]: profile,
  [`${PRODUCT_NAME.toUpperCase()}_CODING_AGENT_SESSION_DIR`]: join(profile, 'sessions'),
  // FinGraph doesn't use coding tools or fd; skip optional catalog/tool downloads.
  PI_OFFLINE: '1',
  FINGRAPH_AS_OF: asOf,
  FINGRAPH_DEMO_DATE: demoDate ?? '',
  FINGRAPH_WEB_URL: `http://127.0.0.1:${port}`,
  FINGRAPH_PYTHON: python,
};
if (offline) {
  env.FINGRAPH_OFFLINE = '1';
  delete env.LLM_API_KEY;
  delete env.OPENCODE_API_KEY;
}
const child = spawn(process.execPath, [
  piCli, '--no-extensions', '--no-skills', '--no-context-files', '--no-prompt-templates', '--no-themes',
  '--theme', join(packageRoot, 'themes', 'fingraph-gold.json'), '--use-theme', 'fingraph-gold',
  '-e', 'builtin:mcp',
  '-e', join(packageRoot, 'extensions', 'fingraph.ts'),
  '--tools', 'mcp__fingraph__*',
  ...(!offline ? ['-e', join(packageRoot, 'extensions', 'usage.mjs'), '--model', `opencode-go/${model}`, '--thinking', 'off'] : []),
  '--system-prompt', join(packageRoot, 'config', 'research.md'),
  ...(demo ? ['--no-session'] : []),
  ...args,
], { cwd: root, env, stdio: 'inherit' });
child.on('error', error => { console.error(`${PRODUCT_NAME} 启动失败：${error.message}`); process.exit(1); });
child.on('exit', code => process.exit(code ?? 1));
