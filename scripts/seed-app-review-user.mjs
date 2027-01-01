#!/usr/bin/env node
/**
 * Create or refresh the App Store / Play reviewer user on the isolated
 * paper-beta Supabase project. Never commit a password.
 *
 * Required environment:
 *   SUPABASE_URL=https://runttiathywsxocuzwow.supabase.co
 *   SUPABASE_SERVICE_ROLE_KEY   (or SUPABASE_SERVICE_KEY)
 *   APP_REVIEW_EMAIL
 *   APP_REVIEW_PASSWORD
 *
 * The paper engine starts a user with no ledger rows at STARTING_BALANCE_GBP=10.
 */

const PRODUCTION_REF = "ksfwqanjkxuxfuusodko";
const BETA_REF = "runttiathywsxocuzwow";

function required(name) {
  const value = String(process.env[name] ?? "").trim();
  if (!value) {
    throw new Error(`${name} is required.`);
  }
  return value;
}

function serviceRoleKey() {
  return String(
    process.env.SUPABASE_SERVICE_ROLE_KEY || process.env.SUPABASE_SERVICE_KEY || "",
  ).trim();
}

async function adminFetch(url, key, path, options = {}) {
  const response = await fetch(`${url}${path}`, {
    ...options,
    headers: {
      Authorization: `Bearer ${key}`,
      apikey: key,
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
  });
  const body = await response.json().catch(() => ({}));
  return { response, body };
}

async function main() {
  const supabaseUrl = required("SUPABASE_URL").replace(/\/+$/, "");
  const email = required("APP_REVIEW_EMAIL").trim().toLowerCase();
  const password = required("APP_REVIEW_PASSWORD");
  const key = serviceRoleKey();

  if (!key) {
    throw new Error("SUPABASE_SERVICE_ROLE_KEY is required.");
  }
  if (supabaseUrl.includes(PRODUCTION_REF) || !supabaseUrl.includes(BETA_REF)) {
    throw new Error("This script only seeds the isolated paper-beta project runttiathywsxocuzwow.");
  }
  if (password.length < 12) {
    throw new Error("APP_REVIEW_PASSWORD must be at least 12 characters.");
  }

  const listed = await adminFetch(
    supabaseUrl,
    key,
    `/auth/v1/admin/users?email=${encodeURIComponent(email)}`,
  );
  const existing = Array.isArray(listed.body?.users)
    ? listed.body.users.find((user) => String(user.email || "").toLowerCase() === email)
    : null;

  let userId = existing?.id;
  if (userId) {
    const updated = await adminFetch(supabaseUrl, key, `/auth/v1/admin/users/${userId}`, {
      method: "PUT",
      body: JSON.stringify({ password, email_confirm: true }),
    });
    if (!updated.response.ok) {
      throw new Error("Unable to refresh the reviewer user.");
    }
  } else {
    const created = await adminFetch(supabaseUrl, key, "/auth/v1/admin/users", {
      method: "POST",
      body: JSON.stringify({
        email,
        password,
        email_confirm: true,
      }),
    });
    if (!created.response.ok || !created.body?.id) {
      throw new Error("Unable to create the reviewer user.");
    }
    userId = created.body.id;
  }

  const ledger = await adminFetch(
    supabaseUrl,
    key,
    `/rest/v1/paper_trade_logs?user_id=eq.${encodeURIComponent(userId)}&select=id`,
    { headers: { Prefer: "count=exact" } },
  );
  if (!ledger.response.ok) {
    throw new Error("Unable to read the reviewer paper ledger.");
  }

  console.log("Reviewer user is ready on the isolated paper-beta project.");
  console.log(`User id: ${userId}`);
  console.log("Paper account: £10 virtual bankroll when the ledger is empty.");
  console.log(`Existing paper ledger rows: ${Array.isArray(ledger.body) ? ledger.body.length : 0}`);
}

main().catch((error) => {
  console.error(error instanceof Error ? error.message : "Seed failed.");
  process.exit(1);
});
