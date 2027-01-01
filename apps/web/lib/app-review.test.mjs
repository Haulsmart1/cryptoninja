import assert from "node:assert/strict";
import test from "node:test";
import {
  isAppReviewEmail,
  qaServiceRoleKey,
} from "./app-review.mjs";

test("reviewer password sign-in matches only APP_REVIEW_EMAIL", () => {
  const env = { APP_REVIEW_EMAIL: "Reviewer@Example.COM" };
  assert.equal(isAppReviewEmail(" reviewer@example.com ", env), true);
  assert.equal(isAppReviewEmail("other@example.com", env), false);
  assert.equal(isAppReviewEmail("reviewer@example.com", {}), false);
});

test("service role key accepts either preview env name", () => {
  assert.equal(qaServiceRoleKey({ SUPABASE_SERVICE_ROLE_KEY: "role-key" }), "role-key");
  assert.equal(qaServiceRoleKey({ SUPABASE_SERVICE_KEY: "engine-key" }), "engine-key");
  assert.equal(qaServiceRoleKey({}), "");
});
