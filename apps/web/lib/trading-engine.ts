import { readJson } from "./api";
import { engineRequest } from "./engine-proxy";

export async function getEngineHealth() {
  return readJson(await engineRequest(undefined, "/health", "GET", false));
}

export async function runPaperTrade(request: Request) {
  return readJson(
    await engineRequest(request, "/paper/run-once", "POST", true),
  );
}
