import { NextResponse } from "next/server";

const ENGINE_URL = process.env.TRADING_ENGINE_URL;

export async function GET() {
  if (!ENGINE_URL) {
    return NextResponse.json(
      { error: "Trading engine is not configured" },
      { status: 503 }
    );
  }

  if (ENGINE_URL.toLowerCase().includes("cryptoninja-o0cg.onrender.com")) {
    return NextResponse.json(
      { error: "QA web app refuses the production trading engine." },
      { status: 503 }
    );
  }

  try {
    const response = await fetch(`${ENGINE_URL}/market/btc`, {
      cache: "no-store",
    });

    if (!response.ok) {
      return NextResponse.json(
        { error: "Trading engine unavailable" },
        { status: 503 }
      );
    }

    const data = await response.json();

    return NextResponse.json(data);
  } catch {
    return NextResponse.json(
      { error: "Unable to connect to trading engine" },
      { status: 503 }
    );
  }
}
