// Experiment-only six-request guard keeps this paired evaluation bounded.
// This extension is never loaded by ordinary web or terminal conversations.
import { appendFileSync } from 'node:fs';

export default function pairedUsage(pi) {
  let requests = 0;
  pi.on('before_agent_start', () => { requests = 0; });
  pi.on('before_provider_request', (_event, ctx) => {
    if (++requests > 6) { ctx.abort(); throw new Error('已达此配对实验的预设模型请求数。'); }
  });
  pi.on('message_end', event => {
    if (event.message?.role !== 'assistant') return;
    const u = event.message.usage;
    const counts = [u?.input, u?.cacheRead, u?.cacheWrite, u?.output, u?.totalTokens];
    const valid = counts.every(n => Number.isSafeInteger(n) && n >= 0) && u.totalTokens > 0;
    appendFileSync(process.env.FINGRAPH_PAIR_METRICS, JSON.stringify(valid ? counts : null) + '\n',
                   { mode: 0o600 });
  });
}
