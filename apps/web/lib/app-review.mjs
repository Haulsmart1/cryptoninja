export function normalizeReviewEmail(value) {
  return String(value ?? "")
    .trim()
    .toLowerCase();
}

export function configuredReviewEmail(env = process.env) {
  return normalizeReviewEmail(env.APP_REVIEW_EMAIL);
}

export function isAppReviewEmail(email, env = process.env) {
  const configured = configuredReviewEmail(env);
  const candidate = normalizeReviewEmail(email);
  return Boolean(configured && candidate && candidate === configured);
}

export function qaServiceRoleKey(env = process.env) {
  return String(env.SUPABASE_SERVICE_ROLE_KEY || env.SUPABASE_SERVICE_KEY || "").trim();
}
