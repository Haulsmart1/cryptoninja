import { engineRequest } from "../../../../lib/engine-proxy";

export const dynamic = "force-dynamic";

export function POST(request: Request) {
  return engineRequest(request, "/autotrader/emergency-stop", "POST", true);
}
