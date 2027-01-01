import { NextResponse } from "next/server";

const engine = process.env.TRADING_ENGINE_URL;

export async function GET() {
  if (!engine) {
    return NextResponse.json(
      { error: "Trading engine is not configured." },
      { status: 503 }
    );
  }

  if (engine.toLowerCase().includes("cryptoninja-o0cg.onrender.com")) {
    return NextResponse.json(
      { error: "QA web app refuses the production trading engine." },
      { status: 503 }
    );
  }

  try {
    const response = await fetch(`${engine}/analysis/BTC-GBP`, {
      cache: "no-store",
    });

    if (!response.ok) {
      return NextResponse.json(
        { error: "Engine unavailable" },
        { status: response.status }
      );
    }

    return NextResponse.json(await response.json());
  } catch {
    return NextResponse.json(
      { error: "Engine unavailable" },
      { status: 503 }
    );
  }
}
