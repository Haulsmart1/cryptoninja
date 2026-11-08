export function errorMessage(value: unknown, fallback: string): string {
  if (typeof value === "string" && value.trim()) return value;
  if (value && typeof value === "object") {
    const data = value as Record<string, unknown>;
    for (const key of ["detail", "error", "message"]) {
      if (typeof data[key] === "string" && data[key]) return data[key];
    }
  }
  return fallback;
}

export async function readJson<T>(response: Response): Promise<T> {
  let data: unknown;
  try {
    data = await response.json();
  } catch {
    throw new Error(`Invalid API response (HTTP ${response.status}).`);
  }
  if (
    !response.ok ||
    !data ||
    typeof data !== "object" ||
    Array.isArray(data) ||
    "error" in data
  ) {
    throw new Error(
      errorMessage(data, `Request failed (HTTP ${response.status}).`),
    );
  }
  return data as T;
}
