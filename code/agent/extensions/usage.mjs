import { randomUUID } from 'node:crypto';
import { isAbsolute, join } from 'node:path';
import { TokenBudget } from '../src/budget.mjs';

export function createUsageExtension(options = {}) {
 return function usageExtension(pi) {
  const provider = options.provider ?? (process.env.LLM_PROVIDER || 'opencode-go');
  const profile = process.env.PI_CODING_AGENT_DIR;
  const web = process.env.FINGRAPH_WEB_RPC === '1';
  const ledger = web ? process.env.FINGRAPH_PI_USAGE_DB :
    provider === 'openai-compatible' && profile ? join(profile, 'usage.sqlite') : undefined;
  // Ordinary chat does not open, charge, or enforce the test ledger. Older
  // .env templates set FINGRAPH_LLM_TEST_TOKEN_LIMIT even for normal users.
  const testLimit = process.env.FINGRAPH_CHAT_TEST_TOKEN_LIMIT?.trim();
  const budget = options.budget ?? (testLimit ? new TokenBudget({
    ...(ledger && (!web || isAbsolute(ledger)) ? { path: ledger } : {}),
    limit: Number(testLimit),
  }) : null);
  const configured = process.env.FINGRAPH_MODEL_MAX_OUTPUT_TOKENS?.trim();
  const output = options.maxOutputTokens ?? (configured ? Number(configured) : undefined);
  if (output !== undefined && (!Number.isSafeInteger(output) || output <= 0))
    throw new Error('请填写模型服务公布的最大输出 token，或留空。');
  const modelId = options.modelId ?? process.env.LLM_MODEL ?? 'deepseek-v4.1-flash';
  let requestId, runId;
  // Pi 1.5 can omit a length-stopped reply from its next context projection.
  // Restore only its plain text, only between the two retained user turns.
  // The raw event keeps its true finish reason; tools/thinking are never replayed.
  let userTurn;
  const interrupted = new Map();
  if (web) pi.on('context', ({ messages }) => {
    const result = [];
    let missing, changed = false;
    for (const msg of messages) {
      if (msg.role === 'user') {
        if (missing) { result.push(missing); changed = true; }
        missing = interrupted.get(msg.timestamp);
      } else if (msg.role === 'assistant' && msg.timestamp === missing?.timestamp) {
        missing = undefined;
      }
      result.push(msg);
    }
    return changed ? { messages: result } : undefined;
  });

  pi.registerCommand('usage', {
    description: '查看可选的本地测试预算',
    handler: async (_args, ctx) => {
      if (!budget) return ctx.ui.notify('未启用本地测试预算。实际用量请查看模型服务账单。', 'info');
      const s = budget.snapshot();
      ctx.ui.notify(`接口已报告 ${s.reported_tokens.toLocaleString()} token；未确认预留 ${s.reserved_tokens.toLocaleString()}；测试上限 ${s.limit.toLocaleString()}。`, 'info');
    },
  });

  pi.on('before_agent_start', async () => { if (budget) runId = randomUUID(); });
  pi.on('before_provider_request', async (event, ctx) => {
    try {
      if (ctx.model?.provider !== provider || ctx.model?.id !== modelId)
        throw new Error('当前会话仅配置了指定模型，请检查 .env 中的 LLM_PROVIDER 和 LLM_MODEL。');
      const payload = event.payload;
      if (payload && typeof payload === 'object' && (!ctx.model.api || ctx.model.api === 'openai-completions')) {
        // Pi may populate a max from fallback metadata even for a custom API.
        // Omit the optional Chat Completions field unless the operator supplied
        // the actual capability (e.g. for a gateway that requires this field).
        const field = provider === 'opencode-go' || 'max_tokens' in payload ? 'max_tokens' : 'max_completion_tokens';
        delete payload.max_tokens;
        delete payload.max_completion_tokens;
        if (output !== undefined) payload[field] = output;
        if (provider === 'opencode-go') payload.thinking = { type: 'disabled' };
      }
      if (budget) {
        if (requestId) budget.uncertain(requestId);
        const ceiling = output ?? ctx.model.maxTokens;
        if (!Number.isSafeInteger(ceiling) || ceiling < 1)
          throw new Error('已启用测试预算，请为测试模型提供真实的最大输出 token。');
        const bytes = Buffer.byteLength(JSON.stringify(payload ?? {}), 'utf8');
        requestId = budget.reserve(ctx.model.id, 'fingraph_agent', bytes, ceiling, runId);
      }
      return payload;
    } catch (error) {
      // Pi reports payload hook errors and continues; a rejected test budget or
      // unauthorized model must cancel the request before it reaches the wire.
      ctx.abort();
      throw error;
    }
  });

  pi.on('message_end', async ({ message }) => {
    if (web && message?.role === 'user') userTurn = message.timestamp;
    if (message?.role !== 'assistant') return;
    if (web && userTurn !== undefined) {
      const text = message.stopReason === 'length' &&
        message.content.filter(block => block.type === 'text' && block.text.trim()).map(({ text }) => ({ type: 'text', text }));
      if (text?.length) interrupted.set(userTurn, { ...message, content: text, stopReason: 'stop' });
      else interrupted.delete(userTurn);
    }
    if (!budget || !requestId) return;
    budget.complete(requestId, message.usage);
    requestId = undefined;
  });
  pi.on('session_shutdown', async () => {
    if (requestId) budget?.uncertain(requestId);
    budget?.close();
  });
 };
}

export default createUsageExtension();
