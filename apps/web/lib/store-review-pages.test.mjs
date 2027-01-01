import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const privacy = readFileSync(new URL("../app/privacy/page.tsx", import.meta.url), "utf8");
const support = readFileSync(new URL("../app/support/page.tsx", import.meta.url), "utf8");
const account = readFileSync(new URL("../app/account/page.tsx", import.meta.url), "utf8");
const login = readFileSync(new URL("../app/login/page.tsx", import.meta.url), "utf8");
const seed = readFileSync(new URL("../../../scripts/seed-app-review-user.mjs", import.meta.url), "utf8");
const deleteRoute = readFileSync(new URL("../app/api/account/delete/route.ts", import.meta.url), "utf8");
const migration = readFileSync(new URL("../../../supabase/migrations/007_delete_my_account.sql", import.meta.url), "utf8");

test("privacy page names the operator, processors and deletion rights", () => {
  for (const value of [
    "Silver Lady Holdings Limited",
    "Church View, Newton Arlosh, Wigton, CA7 5ET, UK",
    "stuartdargue@msn.com",
    "email address",
    "account ID",
    "paper trade history",
    "do not sell",
    "Supabase",
    "Vercel",
    "delete their account",
  ]) {
    assert.match(privacy, new RegExp(value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")));
  }
  assert.doesNotMatch(privacy, /ksfwqanjkxuxfuusodko/);
});

test("support page is public and paper-only", () => {
  assert.match(support, /Support/);
  assert.match(support, /stuartdargue@msn.com/);
  assert.match(support, /paper-trading beta/);
});

test("account and login expose deletion and reviewer password flow", () => {
  assert.match(account, /DeleteAccountButton/);
  assert.match(login, /\/api\/auth\/review-status/);
  assert.match(login, /\/api\/auth\/review-login/);
});

test("account deletion can use the session RPC without a service role key", () => {
  assert.match(deleteRoute, /delete_my_account/);
  assert.match(deleteRoute, /qaServiceRoleKey\(\)/);
  assert.match(migration, /security definer/i);
  assert.match(migration, /set search_path = public, auth/);
  assert.match(migration, /revoke all on function public\.delete_my_account\(\) from public/);
  assert.match(migration, /revoke all on function public\.delete_my_account\(\) from anon/);
  assert.match(migration, /grant execute on function public\.delete_my_account\(\) to authenticated/);
  assert.match(migration, /auth\.uid\(\)/);
  assert.match(migration, /runttiathywsxocuzwow/);
  assert.match(migration, /Do not apply to production/);
});

test("seed script refuses production and never hardcodes a password", () => {
  assert.match(seed, /runttiathywsxocuzwow/);
  assert.match(seed, /ksfwqanjkxuxfuusodko/);
  assert.match(seed, /APP_REVIEW_PASSWORD/);
  assert.doesNotMatch(seed, /password:\s*["'][^"']+["']/);
});
