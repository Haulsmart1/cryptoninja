const NO_STORE = {
  "Cache-Control": "private, no-store, no-cache, must-revalidate",
};

function json(data: unknown, status = 200) {
  return Response.json(data, { status, headers: NO_STORE });
}

// Authentication is verified by the engine against Supabase /auth/v1/user.
// Never replace the caller's token with a service credential here.
export async function engineRequest(
  request: Request | undefined,
  path: string,
  method: "GET" | "POST" = "GET",
  authenticated = true,
): Promise<Response> {
  const authorization = request?.headers.get("authorization");
  if (authenticated && !/^Bearer\s+\S+$/i.test(authorization ?? "")) {
    return json({ error: "A valid Bearer token is required." }, 401);
  }
  const configured = process.env.TRADING_ENGINE_URL?.trim().replace(/\/+$/, "");
  if (!configured)
    return json({ error: "TRADING_ENGINE_URL is not configured." }, 503);

  try {
    const url = new URL(configured);
    if (
      !["http:", "https:"].includes(url.protocol) ||
      url.username ||
      url.password
    ) {
      return json({ error: "Trading engine URL is invalid." }, 503);
    }
    const response = await fetch(`${configured}${path}`, {
      method,
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(method === "POST" ? 60_000 : 30_000),
      headers: {
        Accept: "application/json",
        ...(authenticated && authorization
          ? { Authorization: authorization }
          : {}),
      },
    });
    let data: unknown;
    try {
      data = await response.json();
    } catch {
      // Hosting providers can return HTML suspension/protection pages, even with 200.
      return json(
        {
          error: "Trading engine returned an invalid JSON response.",
          upstream_status: response.status,
        },
        response.ok ? 502 : response.status,
      );
    }
    if (!data || typeof data !== "object" || Array.isArray(data)) {
      return json(
        { error: "Trading engine returned an invalid response." },
        502,
      );
    }
    if (response.ok && "error" in data) return json(data, 502);
    return json(data, response.status);
  } catch (error) {
    const timedOut =
      error instanceof Error &&
      ["TimeoutError", "AbortError"].includes(error.name);
    return json(
      {
        error: timedOut
          ? "Trading engine request timed out."
          : "Unable to connect to trading engine.",
      },
      timedOut ? 504 : 503,
    );
  }
}
