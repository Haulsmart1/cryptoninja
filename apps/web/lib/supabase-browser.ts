import { createBrowserClient } from "@supabase/ssr";
import type { SupabaseClient } from "@supabase/supabase-js";
import { browserSignOutGuard } from "./auth-session-guard.mjs";
import { assertQaIsolation } from "./qa-isolation.mjs";

let browserClient: SupabaseClient | undefined;

function readBrowserCookies() {
  if (typeof document === "undefined") {
    return [];
  }

  return document.cookie
    .split(";")
    .map((part) => part.trim())
    .filter(Boolean)
    .map((part) => {
      const separator = part.indexOf("=");
      const name = separator === -1 ? part : part.slice(0, separator);
      const raw = separator === -1 ? "" : part.slice(separator + 1);
      try {
        return { name, value: decodeURIComponent(raw) };
      } catch {
        return { name, value: raw };
      }
    });
}

function writeBrowserCookies(
  cookiesToSet: {
    name: string;
    value: string;
    options?: {
      maxAge?: number;
      path?: string;
      sameSite?: boolean | "lax" | "strict" | "none";
      secure?: boolean;
      domain?: string;
    };
  }[],
) {
  const clearingSession = cookiesToSet.some(
    ({ name, value, options }) =>
      name.includes("auth-token") && (!value || options?.maxAge === 0),
  );

  if (clearingSession && browserSignOutGuard.shouldIgnoreSessionClear()) {
    return;
  }

  cookiesToSet.forEach(({ name, value, options }) => {
    const parts = [`${name}=${encodeURIComponent(value ?? "")}`];
    parts.push(`Path=${options?.path ?? "/"}`);
    if (options?.maxAge !== undefined) {
      parts.push(`Max-Age=${options.maxAge}`);
    }
    if (options?.domain) {
      parts.push(`Domain=${options.domain}`);
    }
    const sameSite = options?.sameSite ?? "lax";
    parts.push(`SameSite=${sameSite === true ? "Strict" : String(sameSite)}`);
    if (options?.secure) {
      parts.push("Secure");
    }
    document.cookie = parts.join("; ");
  });
}

export function createClient(): SupabaseClient {
  if (browserClient) {
    return browserClient;
  }

  // Next.js only inlines direct literal NEXT_PUBLIC_ references in the browser.
  // Passing the process.env object leaves those values empty on the client.
  const supabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const supabaseAnonKey =
    process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;

  assertQaIsolation({
    NEXT_PUBLIC_SUPABASE_URL: supabaseUrl,
    NEXT_PUBLIC_SUPABASE_ANON_KEY: supabaseAnonKey,
  });

  if (!supabaseUrl || !supabaseAnonKey) {
    throw new Error(
      "Supabase browser environment variables are missing."
    );
  }

  browserClient = createBrowserClient(
    supabaseUrl,
    supabaseAnonKey,
    {
      cookies: {
        getAll() {
          return readBrowserCookies();
        },
        setAll(cookiesToSet) {
          writeBrowserCookies(cookiesToSet);
        },
      },
    }
  );

  browserClient.auth.onAuthStateChange((_event, session) => {
    browserSignOutGuard.noteOwner(session?.user?.id ?? null);
  });

  return browserClient;
}
