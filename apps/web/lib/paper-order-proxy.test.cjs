const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const test = require('node:test');
const ts = require('typescript');

const compiled = ts.transpileModule(readFileSync(`${__dirname}/../app/api/trading/paper-order/route.ts`, 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText;

function harness({ env, upstream } = {}) {
  const calls = [];
  const exports = {};
  const isolation = {
    qaEngineError(current = env) {
      if (!current.TRADING_ENGINE_URL) return 'QA trading engine URL is missing.';
      if (String(current.TRADING_ENGINE_URL).includes('cryptoninja-o0cg.onrender.com')) {
        return 'QA web app refuses the production trading engine.';
      }
      return null;
    },
  };
  new Function('require', 'exports', 'process', 'fetch', 'AbortSignal', compiled)(
    name => {
      if (name === 'next/server') return { NextResponse: { json: Response.json } };
      if (name.endsWith('engine-proxy')) {
        return {
          isolatedEngineUrl() {
            const error = isolation.qaEngineError(env);
            if (error) {
              return { error: Response.json({ error }, { status: 503 }) };
            }
            return { engineUrl: String(env.TRADING_ENGINE_URL).replace(/\/+$/, '') };
          },
        };
      }
      throw new Error(`Unexpected import ${name}`);
    },
    exports,
    { env },
    async (...args) => { calls.push(args); return upstream ? upstream(...args) : Response.json({ executed: true, cash_gbp: 9 }); },
    { timeout: () => new AbortController().signal },
  );
  return {
    calls,
    post: (body, authorization = 'Bearer synthetic-token') => exports.POST(new Request('https://app.example/api/trading/paper-order', {
      method: 'POST',
      headers: {
        ...(authorization ? { authorization } : {}),
        'content-type': 'application/json',
      },
      body: JSON.stringify(body),
    })),
  };
}

test('unauthenticated or production engine requests never reach the engine', async () => {
  const missingAuth = harness({ env: { TRADING_ENGINE_URL: 'https://qa-engine.example' } });
  assert.equal((await missingAuth.post({ amount_gbp: 1 }, null)).status, 401);
  assert.equal(missingAuth.calls.length, 0);

  const production = harness({ env: { TRADING_ENGINE_URL: 'https://cryptoninja-o0cg.onrender.com' } });
  assert.equal((await production.post({ amount_gbp: 1 })).status, 503);
  assert.equal(production.calls.length, 0);
});

test('client-supplied user ids are rejected before the engine', async () => {
  const h = harness({ env: { TRADING_ENGINE_URL: 'https://qa-engine.example' } });
  const response = await h.post({ amount_gbp: 1, user_id: 'someone-else' });
  assert.equal(response.status, 400);
  assert.equal(h.calls.length, 0);
});

test('a signed-in paper order is forwarded without a client user id', async () => {
  const h = harness({ env: { TRADING_ENGINE_URL: 'https://qa-engine.example///' } });
  const response = await h.post({ amount_gbp: 1, side: 'buy', symbol: 'BTC-GBP' });
  assert.equal(response.status, 200);
  assert.equal(h.calls.length, 1);
  assert.equal(h.calls[0][0], 'https://qa-engine.example/paper/order');
  const forwarded = JSON.parse(h.calls[0][1].body);
  assert.deepEqual(forwarded, { symbol: 'BTC-GBP', side: 'buy', amount_gbp: 1 });
});
