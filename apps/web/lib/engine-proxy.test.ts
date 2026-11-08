import assert from "node:assert/strict";
import test, { afterEach, beforeEach } from "node:test";
import { engineRequest } from "./engine-proxy";
import { readJson } from "./api";
import { GET as livePortfolio } from "../app/api/portfolio-live/route";
import { POST as runPaper } from "../app/api/trading/run-paper/route";
import { POST as stop } from "../app/api/autotrader/stop/route";

const originalFetch = globalThis.fetch;
const originalUrl = process.env.TRADING_ENGINE_URL;
const authenticated = () =>
  new Request("http://localhost/api", {
    headers: { Authorization: "Bearer user-token" },
  });
beforeEach(() => {
  process.env.TRADING_ENGINE_URL = " https://engine.example/// ";
});
afterEach(() => {
  globalThis.fetch = originalFetch;
  if (originalUrl === undefined) delete process.env.TRADING_ENGINE_URL;
  else process.env.TRADING_ENGINE_URL = originalUrl;
});

test("private proxies reject missing/malformed auth before any upstream access", async () => {
  let calls = 0;
  globalThis.fetch = async () => {
    calls++;
    return Response.json({});
  };
  for (const auth of [undefined, "Basic abc", "Bearer ", "Bearer a b"]) {
    const request = new Request("http://localhost", {
      headers: auth ? { Authorization: auth } : {},
    });
    for (const handler of [livePortfolio, runPaper, stop])
      assert.equal((await handler(request)).status, 401);
  }
  assert.equal(calls, 0);
});

test("proxy trims URL, forwards the user's token and method, and never caches responses", async () => {
  globalThis.fetch = async (input, init) => {
    assert.equal(input, "https://engine.example/paper/run-once");
    assert.equal(init?.method, "POST");
    assert.equal(init?.cache, "no-store");
    assert.equal(
      new Headers(init?.headers).get("Authorization"),
      "Bearer user-token",
    );
    assert.ok(init?.signal instanceof AbortSignal);
    assert.equal(init?.redirect, "error");
    return Response.json({ executed: false, reason: "HOLD" });
  };
  const result = await runPaper(authenticated());
  assert.equal(result.status, 200);
  assert.match(result.headers.get("Cache-Control") ?? "", /private, no-store/);
});

test("missing config is 503, including stop, and legacy portfolio-live requires auth", async () => {
  delete process.env.TRADING_ENGINE_URL;
  assert.equal((await stop(authenticated())).status, 503);
  assert.equal(
    (await livePortfolio(new Request("http://localhost"))).status,
    401,
  );
});

test("preserves real upstream errors and rejects HTML or malformed success payloads", async () => {
  globalThis.fetch = async () =>
    Response.json({ detail: "Expired session." }, { status: 401 });
  assert.equal(
    (await engineRequest(authenticated(), "/portfolio")).status,
    401,
  );
  globalThis.fetch = async () => new Response("<html>Service suspended</html>");
  const html = await engineRequest(authenticated(), "/portfolio");
  assert.equal(html.status, 502);
  assert.doesNotMatch(await html.text(), /<html>/);
  for (const body of [null, [], "healthy", { error: "failed" }]) {
    globalThis.fetch = async () => Response.json(body);
    assert.equal(
      (await engineRequest(authenticated(), "/portfolio")).status,
      502,
    );
  }
});

test("connection and timeout failures have distinct statuses with no internal URL or token leakage", async () => {
  globalThis.fetch = async () => {
    throw new Error("secret-internal-url user-token");
  };
  const unavailable = await engineRequest(authenticated(), "/portfolio");
  assert.equal(unavailable.status, 503);
  assert.doesNotMatch(await unavailable.text(), /secret|user-token/);
  globalThis.fetch = async () => {
    throw new DOMException("Timeout", "TimeoutError");
  };
  assert.equal(
    (await engineRequest(authenticated(), "/portfolio")).status,
    504,
  );
});

test("API reader surfaces FastAPI errors, handles non-JSON and rejects false success", async () => {
  await assert.rejects(
    readJson(Response.json({ detail: "Daily loss limit." }, { status: 409 })),
    /Daily loss/,
  );
  await assert.rejects(
    readJson(new Response("Bad gateway", { status: 502 })),
    /Invalid API response.*502/,
  );
  await assert.rejects(
    readJson(Response.json({ error: "Storage unavailable." })),
    /Storage unavailable/,
  );
  await assert.rejects(
    readJson(
      Response.json({ detail: [{ message: "invalid" }] }, { status: 422 }),
    ),
    /HTTP 422/,
  );
});
