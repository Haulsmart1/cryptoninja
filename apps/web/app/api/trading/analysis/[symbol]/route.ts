import { engineRequest } from "../../../../../lib/engine-proxy";

export const dynamic = "force-dynamic";

export async function GET(
  request: Request,
  { params }: { params: Promise<{ symbol: string }> },
) {
  const { symbol } = await params;
  return engineRequest(
    request,
    `/analysis/${encodeURIComponent(symbol)}`,
    "GET",
    false,
  );
}
