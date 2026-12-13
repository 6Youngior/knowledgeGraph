// Read only the usage counters of this isolated Pi process. The project's
// existing usage extension still enforces its budget and records its ledger.
import { appendFileSync } from 'node:fs';

export default function pairedUsage(pi) {
  pi.on('message_end', event => {
    if (event.message?.role !== 'assistant') return;
    const u = event.message.usage;
    const counts = [u?.input, u?.cacheRead, u?.cacheWrite, u?.output, u?.totalTokens];
    const valid = counts.every(n => Number.isSafeInteger(n) && n >= 0) && u.totalTokens > 0;
    appendFileSync(process.env.FINGRAPH_PAIR_METRICS, JSON.stringify(valid ? counts : null) + '\n',
                   { mode: 0o600 });
  });
}
