import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, rmSync } from 'node:fs';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { TokenBudget } from '../src/budget.mjs';
import { createUsageExtension } from '../extensions/usage.mjs';

function fixture(t, limit = 10000) {
  const dir = mkdtempSync(join(tmpdir(), 'fingraph-budget-'));
  const budget = new TokenBudget({ path: join(dir, 'usage.sqlite'), limit });
  t.after(() => { budget.close(); rmSync(dir, { recursive: true, force: true }); });
  return budget;
}

test('reservations block a second request before reported usage is known', t => {
  const budget = fixture(t, 4000);
  budget.reserve('model', 'test', 1000, 1000, 'run');
  assert.throws(() => budget.reserve('model', 'test', 0, 0, 'run'), /预算不足/);
  assert.equal(budget.snapshot().reserved_tokens, 3024);
});

test('completion includes cache input and is idempotent', t => {
  const budget = fixture(t);
  const id = budget.reserve('model', 'test', 100, 100, 'run');
  budget.complete(id, { input: 10, cacheRead: 20, output: 5, totalTokens: 35 });
  budget.complete(id, { input: 1000, output: 1000, totalTokens: 2000 });
  assert.equal(budget.snapshot().reported_tokens, 35);
  assert.equal(budget.snapshot().reserved_tokens, 0);
});

test('missing usage retains the reservation instead of counting the call as free', t => {
  const budget = fixture(t);
  const id = budget.reserve('model', 'test', 100, 100, 'run');
  budget.complete(id, {});
  assert.equal(budget.snapshot().reported_tokens, 0);
  assert.equal(budget.snapshot().reserved_tokens, 1224);
});

test('the extension explicitly aborts when Pi would otherwise swallow a hook error', async t => {
  const budget = fixture(t, 10);
  const handlers = new Map();
  createUsageExtension({ budget, modelId: 'model' })({
    on: (name, fn) => handlers.set(name, fn), registerCommand() {},
  });
  let aborted = false;
  await assert.rejects(handlers.get('before_provider_request')({ payload: {} }, {
    model: { id: 'model', provider: 'opencode-go', maxTokens: 128 }, abort() { aborted = true; },
  }), /预算不足/);
  assert.equal(aborted, true);
  assert.equal(budget.snapshot().requests, 0);
});

test('model changes are rejected before reserving or sending a request', async t => {
  const budget = fixture(t);
  const handlers = new Map();
  createUsageExtension({ budget, modelId: 'authorized' })({
    on: (name, fn) => handlers.set(name, fn), registerCommand() {},
  });
  let aborted = false;
  await assert.rejects(handlers.get('before_provider_request')({ payload: {} }, {
    model: { id: 'other', provider: 'opencode-go', maxTokens: 128 }, abort() { aborted = true; },
  }), /仅配置/);
  assert.equal(aborted, true);
  assert.equal(budget.snapshot().requests, 0);
});

test('ordinary OpenCode and compatible chat forward seven tool rounds and the final response without project caps', async () => {
  for (const provider of ['opencode-go','openai-compatible']) {
    const hooks = new Map();
    createUsageExtension({provider, modelId: 'model'})({
      on: (name, cb) => hooks.set(name, cb), registerCommand() {},
    });
    const ctx = {model:{provider,id:'model'}, abort(){assert.fail('ordinary requests must not be aborted');}};
    await hooks.get('before_agent_start')();
    for (let i=0; i<8; i++) {
      const payload = await hooks.get('before_provider_request')({payload:{max_tokens:1024, max_completion_tokens:4096}},ctx);
      assert(!('max_tokens' in payload));
      assert(!('max_completion_tokens' in payload));
      if (provider==='opencode-go') assert.deepEqual(payload.thinking,{type:'disabled'});
      await hooks.get('message_end')({message:{role:'assistant'}});
    }
    await hooks.get('session_shutdown')();
  }
});

test('an explicitly configured provider capability is not silently clamped', async () => {
  for (const provider of ['opencode-go','openai-compatible']) {
    const hooks = new Map();
    createUsageExtension({provider, modelId:'model', maxOutputTokens:65536})({
      on:(name, cb)=>hooks.set(name,cb),registerCommand(){},
    });
    const result=await hooks.get('before_provider_request')({payload:{max_completion_tokens:1024}},{
      model:{provider,id:'model'}, abort(){assert.fail();},
    });
    assert.equal(provider==='opencode-go'?result.max_tokens:result.max_completion_tokens,65536);
  }
});

test('protocols requiring max_tokens retain the native provider field', async () => {
  const handlers=new Map();
  createUsageExtension({provider:'opencode-go', modelId:'model'})({
    on:(name,cb)=>handlers.set(name,cb), registerCommand(){},
  });
  const payload={max_tokens:64000};
  const result=await handlers.get('before_provider_request')({payload},{
    model:{provider:'opencode-go',id:'model',api:'anthropic-messages',maxTokens:64000},abort(){assert.fail();},
  });
  assert.deepEqual(result,{max_tokens:64000});
});

test('web context restores only missed visible text between the original user turns', async t => {
  const previous = process.env.FINGRAPH_WEB_RPC;
  process.env.FINGRAPH_WEB_RPC = '1';
  t.after(() => { if (previous === undefined) delete process.env.FINGRAPH_WEB_RPC; else process.env.FINGRAPH_WEB_RPC = previous; });
  const hooks = new Map();
  createUsageExtension({provider:'openai-compatible',modelId:'model'})({
    on:(name,cb)=>hooks.set(name,cb), registerCommand(){},
  });
  const user={role:'user',timestamp:10,content:'first'}, next={role:'user',timestamp:30,content:'next'};
  const partial={role:'assistant',timestamp:20,stopReason:'length',content:[
    {type:'thinking',thinking:'excluded'}, {type:'text',text:'visible'}, {type:'toolCall',name:'not-replayed'},
  ]};
  const run = messages => hooks.get('context')({messages});
  await hooks.get('message_end')({message:user});
  await hooks.get('message_end')({message:partial});
  assert.equal(run([user]), undefined);              // not a new user turn
  assert.equal(run([user,partial,next]), undefined); // Pi already kept it
  assert.equal(run([next]), undefined);              // don't undo real context compaction
  assert.deepEqual(run([user,next]).messages[1].content,[{type:'text',text:'visible'}]);
  assert.equal(partial.stopReason,'length');
});
