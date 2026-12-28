import { createServerClient } from "@supabase/ssr";
import { cookies } from "next/headers";
import { assertQaIsolation } from "./qa-isolation.mjs";

export async function createSupabaseServerClient() {
  assertQaIsolation();

  const cookieStore = await cookies();

  return createServerClient(
    process.env.NEXT_PUBLIC_SUPABASE_URL!,
    process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!,
    {
      cookies: {
        get(name: string) {
          return cookieStore.get(name)?.value;
        },
        set() {},
        remove() {},
      },
    }
  );
}
