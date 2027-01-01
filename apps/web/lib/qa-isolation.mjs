export const PRODUCTION_SUPABASE_REF = "ksfwqanjkxuxfuusodko";
export const BETA_SUPABASE_REF = "runttiathywsxocuzwow";
export const PRODUCTION_ENGINE_HOST = "cryptoninja-o0cg.onrender.com";

export const BLOCKED_SECRET_NAMES = [
  "COINBASE_API_KEY",
  "COINBASE_API_SECRET",
  "COINBASE_API_PASSPHRASE",
  "EXCHANGE_CREDENTIALS_KEY",
  "STRIPE_SECRET_KEY",
  "STRIPE_WEBHOOK_SECRET",
  "SQUARE_ACCESS_TOKEN",
];

function hostnameOf(url) {
  try {
    return new URL(url).hostname.toLowerCase();
  } catch {
    return "";
  }
}

export function supabaseProjectRef(url) {
  const host = hostnameOf(url);
  if (!host.endsWith(".supabase.co")) {
    return null;
  }
  return host.split(".")[0] || null;
}

export function qaIsolationError(env = process.env) {
  for (const name of BLOCKED_SECRET_NAMES) {
    if (String(env[name] ?? "").trim()) {
      return "Paper-only beta refuses exchange or billing credentials.";
    }
  }

  const supabaseUrl = String(env.NEXT_PUBLIC_SUPABASE_URL ?? "").trim();
  const supabaseAnonKey = String(env.NEXT_PUBLIC_SUPABASE_ANON_KEY ?? "").trim();

  if (!supabaseUrl || !supabaseAnonKey) {
    return "QA Supabase configuration is missing.";
  }

  if (supabaseUrl.includes(PRODUCTION_SUPABASE_REF)) {
    return "QA web app refuses the production Supabase project.";
  }

  const ref = supabaseProjectRef(supabaseUrl);
  const host = hostnameOf(supabaseUrl);
  const localOrTestHost =
    host === "localhost" ||
    host === "127.0.0.1" ||
    host.endsWith(".example.invalid") ||
    host.endsWith(".example");

  if (ref !== BETA_SUPABASE_REF && !localOrTestHost) {
    return "QA Supabase configuration is missing or not isolated.";
  }

  return null;
}

export function qaEngineError(env = process.env) {
  const isolationError = qaIsolationError(env);
  if (isolationError) {
    return isolationError;
  }

  const engineUrl = String(env.TRADING_ENGINE_URL ?? "").trim();
  if (!engineUrl) {
    return "QA trading engine URL is missing.";
  }

  if (engineUrl.toLowerCase().includes(PRODUCTION_ENGINE_HOST)) {
    return "QA web app refuses the production trading engine.";
  }

  return null;
}

export function assertQaIsolation(env = process.env) {
  const error = qaIsolationError(env);
  if (error) {
    throw new Error(error);
  }
}

export function assertQaEngine(env = process.env) {
  const error = qaEngineError(env);
  if (error) {
    throw new Error(error);
  }
}
