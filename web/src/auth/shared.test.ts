import assert from "node:assert/strict";
import { test } from "node:test";
import { isShared, mayLockOut } from "./shared";

test("nobody can lock others out of the test logins", () => {
  assert.ok(isShared("Asha@Demo.Twiggy.Example"));
  assert.ok(!isShared("asha@demo.twiggy.example.com"));
  assert.ok(!isShared("asha@example.com"));
  for (const path of ["/change-password", "/delete-user", "/update-user", "/revoke-sessions"]) assert.ok(mayLockOut(path));
  for (const path of ["/sign-in/email", "/sign-out", "/get-session"]) assert.ok(!mayLockOut(path));
});
