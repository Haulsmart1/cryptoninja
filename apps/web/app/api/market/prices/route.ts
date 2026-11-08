import { NextResponse } from "next/server";

const PRODUCTS = ["BTC-GBP", "ETH-GBP", "SOL-GBP"];

export async function GET() {
  const results = await Promise.all(
    PRODUCTS.map(async (productId) => {
      try {
        const response = await fetch(`https://api.exchange.coinbase.com/products/${productId}/ticker`, {
          cache: "no-store",
          signal: AbortSignal.timeout(10_000),
          headers: { Accept: "application/json" },
        });
        if (!response.ok) return [productId, null] as const;
        const data: { price?: string } = await response.json();
        const price = Number(data.price);
        return [productId, Number.isFinite(price) && price > 0 ? price : null] as const;
      } catch {
        return [productId, null] as const;
      }
    }),
  );
  return NextResponse.json(Object.fromEntries(results), {
    status: results.some(([, price]) => price !== null) ? 200 : 503,
    headers: { "Cache-Control": "no-store, no-cache, must-revalidate" },
  });
}
