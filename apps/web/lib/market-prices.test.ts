import assert from "node:assert/strict";
import test, { afterEach } from "node:test";
import { GET } from "../app/api/market/prices/route";

const originalFetch = globalThis.fetch;
afterEach(() => { globalThis.fetch = originalFetch; });

test("one failed market quote preserves other valid GBP quotes", async () => {
  globalThis.fetch = async (input, init) => {
    assert.ok(init?.signal instanceof AbortSignal);
    if (String(input).includes("BTC-GBP")) return Response.json({ price: "50000" });
    if (String(input).includes("ETH-GBP")) throw new Error("Provider unavailable.");
    return Response.json({ price: "not-a-price" });
  };
  const response = await GET();
  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), { "BTC-GBP": 50000, "ETH-GBP": null, "SOL-GBP": null });
});

test("complete market failure returns 503 and missing values, never invented zeros", async () => {
  globalThis.fetch = async () => new Response("Service unavailable.", { status: 503 });
  const response = await GET();
  assert.equal(response.status, 503);
  assert.deepEqual(await response.json(), { "BTC-GBP": null, "ETH-GBP": null, "SOL-GBP": null });
});
