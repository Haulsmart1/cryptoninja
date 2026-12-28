export const PRODUCTION_SUPABASE_REF: string;
export const BETA_SUPABASE_REF: string;
export const PRODUCTION_ENGINE_HOST: string;
export const BLOCKED_SECRET_NAMES: string[];

export function supabaseProjectRef(url: string): string | null;
export function qaIsolationError(env?: Record<string, string | undefined>): string | null;
export function qaEngineError(env?: Record<string, string | undefined>): string | null;
export function assertQaIsolation(env?: Record<string, string | undefined>): void;
export function assertQaEngine(env?: Record<string, string | undefined>): void;
