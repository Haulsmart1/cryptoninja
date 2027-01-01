import { NextResponse } from "next/server";
import { isAppReviewEmail, normalizeReviewEmail } from "../../../../lib/app-review.mjs";
import { qaIsolationError } from "../../../../lib/qa-isolation.mjs";
import { createSupabaseRouteClient } from "../../../../lib/supabase-route";

export const dynamic = "force-dynamic";

const headers = {
  "Cache-Control": "private, no-store",
};

export async function POST(request: Request) {
  const isolationError = qaIsolationError();
  if (isolationError) {
    return NextResponse.json({ error: isolationError }, { status: 503, headers });
  }

  const origin = request.headers.get("origin");
  if (origin !== new URL(request.url).origin) {
    return NextResponse.json(
      { error: "Reviewer sign-in must come from this site." },
      { status: 403, headers },
    );
  }

  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json(
      { error: "Enter the reviewer email and password." },
      { status: 400, headers },
    );
  }

  const email =
    body && typeof body === "object" && "email" in body
      ? normalizeReviewEmail((body as { email?: unknown }).email)
      : "";
  const password =
    body && typeof body === "object" && "password" in body
      ? String((body as { password?: unknown }).password ?? "")
      : "";

  if (!isAppReviewEmail(email)) {
    return NextResponse.json(
      { error: "Password sign-in is not available for this email." },
      { status: 403, headers },
    );
  }

  if (!password) {
    return NextResponse.json(
      { error: "Enter the reviewer password." },
      { status: 400, headers },
    );
  }

  const supabase = await createSupabaseRouteClient();
  const { error } = await supabase.auth.signInWithPassword({ email, password });
  if (error) {
    return NextResponse.json(
      { error: "Reviewer sign-in failed." },
      { status: 401, headers },
    );
  }

  return NextResponse.json({ signedIn: true }, { headers });
}
