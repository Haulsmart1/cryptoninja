import { engineRequest } from "../../../../lib/engine-proxy";

export const dynamic = "force-dynamic";

export function GET(request: Request) {
  return engineRequest(request, "/autotrader/status", "GET", true);
}
