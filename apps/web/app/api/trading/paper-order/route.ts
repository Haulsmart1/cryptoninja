import { NextRequest, NextResponse } from "next/server";
import { isolatedEngineUrl } from "../../../../lib/engine-proxy";

export const dynamic = "force-dynamic";

const responseHeaders = {
  "Cache-Control": "private, no-store, no-cache, must-revalidate",
};

export async function POST(request: NextRequest) {
  const authorization = request.headers.get("authorization");
  if (!authorization) {
    return NextResponse.json(
      { error: "Authentication is required." },
      { status: 401, headers: responseHeaders },
    );
  }

  const isolated = isolatedEngineUrl();
  if (isolated.error) {
    return isolated.error;
  }

  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json(
      { error: "Paper order body must be JSON." },
      { status: 400, headers: responseHeaders },
    );
  }

  if (!body || typeof body !== "object" || Array.isArray(body)) {
    return NextResponse.json(
      { error: "Paper order body must be an object." },
      { status: 400, headers: responseHeaders },
    );
  }

  const payload = body as Record<string, unknown>;
  if ("user_id" in payload || "userId" in payload) {
    return NextResponse.json(
      { error: "Client-supplied user ids are not accepted." },
      { status: 400, headers: responseHeaders },
    );
  }

  try {
    const response = await fetch(`${isolated.engineUrl}/paper/order`, {
      method: "POST",
      cache: "no-store",
      signal: AbortSignal.timeout(10_000),
      headers: {
        Accept: "application/json",
        Authorization: authorization,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        symbol: payload.symbol ?? "BTC-GBP",
        side: payload.side ?? "buy",
        amount_gbp: payload.amount_gbp,
      }),
    });

    const data = await response.json().catch(() => ({
      error: "Trading engine returned an invalid response.",
    }));

    return NextResponse.json(data, {
      status: response.status,
      headers: responseHeaders,
    });
  } catch {
    return NextResponse.json(
      { error: "Unable to connect to trading engine." },
      { status: 503, headers: responseHeaders },
    );
  }
}
