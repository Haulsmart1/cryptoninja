import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import test from "node:test";
import { qaIsolationError } from "./qa-isolation.mjs";

const webRoot = new URL("..", import.meta.url);

function walk(dir, files = []) {
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) {
      if (name === "node_modules" || name === ".next") continue;
      walk(path, files);
    } else if (/\.(ts|tsx|mjs|js)$/.test(name)) {
      files.push(path);
    }
  }
  return files;
}

test("browser Supabase client passes direct public env references into isolation", () => {
  const source = readFileSync(new URL("./supabase-browser.ts", import.meta.url), "utf8");
  assert.match(source, /process\.env\.NEXT_PUBLIC_SUPABASE_URL/);
  assert.match(source, /process\.env\.NEXT_PUBLIC_SUPABASE_ANON_KEY/);
  assert.match(
    source,
    /assertQaIsolation\(\{\s*NEXT_PUBLIC_SUPABASE_URL: supabaseUrl,\s*NEXT_PUBLIC_SUPABASE_ANON_KEY: supabaseAnonKey,\s*\}\)/,
  );
  assert.doesNotMatch(source, /assertQaIsolation\(\)/);
});

test("explicit browser public env is accepted and an empty object fails closed", () => {
  assert.equal(
    qaIsolationError({
      NEXT_PUBLIC_SUPABASE_URL: "https://runttiathywsxocuzwow.supabase.co",
      NEXT_PUBLIC_SUPABASE_ANON_KEY: "qa-anon-placeholder",
    }),
    null,
  );
  assert.match(qaIsolationError({}) ?? "", /missing/);
});

test("client modules do not read process.env through the object or dynamic keys", () => {
  const clientFiles = walk(webRoot.pathname).filter((path) => {
    const source = readFileSync(path, "utf8");
    return source.includes('"use client"') || path.endsWith("supabase-browser.ts") || path.endsWith("auth-fetch.ts");
  });

  assert.ok(clientFiles.length > 0);
  for (const path of clientFiles) {
    const source = readFileSync(path, "utf8");
    assert.doesNotMatch(
      source,
      /process\.env\[/,
      `${path} uses dynamic process.env access`,
    );
    assert.doesNotMatch(
      source,
      /assertQaIsolation\(\)/,
      `${path} calls assertQaIsolation without direct public env values`,
    );
    assert.doesNotMatch(
      source,
      /qaIsolationError\(\)/,
      `${path} calls qaIsolationError without direct public env values`,
    );
  }
});
