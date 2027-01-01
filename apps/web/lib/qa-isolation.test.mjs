import assert from "node:assert/strict";
import test from "node:test";
import {
  qaEngineError,
  qaIsolationError,
} from "./qa-isolation.mjs";

const isolated = {
  NEXT_PUBLIC_SUPABASE_URL: "https://runttiathywsxocuzwow.supabase.co",
  NEXT_PUBLIC_SUPABASE_ANON_KEY: "qa-anon-placeholder",
  TRADING_ENGINE_URL: "https://qa-engine.example",
};

test("isolated QA configuration is accepted", () => {
  assert.equal(qaIsolationError(isolated), null);
  assert.equal(qaEngineError(isolated), null);
});

test("production Supabase and engine are refused", () => {
  assert.match(
    qaIsolationError({
      ...isolated,
      NEXT_PUBLIC_SUPABASE_URL: "https://ksfwqanjkxuxfuusodko.supabase.co",
    }) ?? "",
    /production Supabase/,
  );
  assert.match(
    qaEngineError({
      ...isolated,
      TRADING_ENGINE_URL: "https://cryptoninja-o0cg.onrender.com",
    }) ?? "",
    /production trading engine/,
  );
});

test("missing QA configuration fails closed", () => {
  assert.match(qaIsolationError({}) ?? "", /missing/);
  assert.match(
    qaEngineError({
      NEXT_PUBLIC_SUPABASE_URL: isolated.NEXT_PUBLIC_SUPABASE_URL,
      NEXT_PUBLIC_SUPABASE_ANON_KEY: isolated.NEXT_PUBLIC_SUPABASE_ANON_KEY,
    }) ?? "",
    /engine URL is missing/,
  );
});

test("exchange or billing credentials fail closed", () => {
  assert.match(
    qaIsolationError({
      ...isolated,
      COINBASE_API_KEY: "present",
    }) ?? "",
    /exchange or billing/,
  );
});
