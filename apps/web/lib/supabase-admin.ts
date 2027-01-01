import { createClient } from "@supabase/supabase-js";
import { qaServiceRoleKey } from "./app-review.mjs";
import {
  BETA_SUPABASE_REF,
  PRODUCTION_SUPABASE_REF,
  assertQaIsolation,
  supabaseProjectRef,
} from "./qa-isolation.mjs";

export function createQaAdminClient(env = process.env) {
  assertQaIsolation(env);

  const url = String(env.NEXT_PUBLIC_SUPABASE_URL ?? "").trim();
  const serviceRoleKey = qaServiceRoleKey(env);

  if (!url || url.includes(PRODUCTION_SUPABASE_REF)) {
    throw new Error("QA web app refuses the production Supabase project.");
  }

  if (supabaseProjectRef(url) !== BETA_SUPABASE_REF) {
    throw new Error("Account deletion requires the isolated paper-beta Supabase project.");
  }

  if (!serviceRoleKey) {
    throw new Error("SUPABASE_SERVICE_ROLE_KEY is missing.");
  }

  return createClient(url, serviceRoleKey, {
    auth: {
      persistSession: false,
      autoRefreshToken: false,
    },
  });
}
