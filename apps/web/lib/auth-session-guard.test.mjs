import assert from "node:assert/strict";
import test from "node:test";
import { createSignOutGuard } from "./auth-session-guard.mjs";

test("late sign-out clear is ignored after a different account is present", () => {
  const guard = createSignOutGuard();
  guard.noteOwner("user-a");
  guard.beginSignOut("user-a");
  guard.noteOwner("user-b");
  assert.equal(guard.shouldIgnoreSessionClear(), true);
});

test("sign-out clear proceeds when the same owner is still current", () => {
  const guard = createSignOutGuard();
  guard.noteOwner("user-a");
  guard.beginSignOut("user-a");
  assert.equal(guard.shouldIgnoreSessionClear(), false);
  guard.endSignOut();
  assert.equal(guard.shouldIgnoreSessionClear(), false);
});
