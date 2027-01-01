import { NextResponse } from "next/server";
import { isAppReviewEmail } from "../../../../lib/app-review.mjs";
import { qaIsolationError } from "../../../../lib/qa-isolation.mjs";

export const dynamic = "force-dynamic";

const headers = {
  "Cache-Control": "private, no-store",
};

export async function POST(request: Request) {
  const isolationError = qaIsolationError();
  if (isolationError) {
    return NextResponse.json({ error: isolationError }, { status: 503, headers });
  }

  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ password: false }, { headers });
  }

  const email =
    body && typeof body === "object" && "email" in body
      ? (body as { email?: unknown }).email
      : "";

  return NextResponse.json(
    { password: isAppReviewEmail(email) },
    { headers },
  );
}
