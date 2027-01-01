export function normalizeReviewEmail(value: unknown): string;
export function configuredReviewEmail(env?: NodeJS.ProcessEnv): string;
export function isAppReviewEmail(email: unknown, env?: NodeJS.ProcessEnv): boolean;
export function qaServiceRoleKey(env?: NodeJS.ProcessEnv): string;
