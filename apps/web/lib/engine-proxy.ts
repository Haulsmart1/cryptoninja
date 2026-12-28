import { NextResponse } from "next/server";
import { qaEngineError } from "./qa-isolation.mjs";

export function isolatedEngineUrl():
  | { engineUrl: string; error?: undefined }
  | { engineUrl?: undefined; error: NextResponse } {
  const isolationError = qaEngineError();
  if (isolationError) {
    return {
      error: NextResponse.json(
        { error: isolationError },
        {
          status: 503,
          headers: {
            "Cache-Control": "private, no-store",
          },
        },
      ),
    };
  }

  return {
    engineUrl: String(process.env.TRADING_ENGINE_URL)
      .trim()
      .replace(/\/+$/, ""),
  };
}
