import { expect, test, type BrowserContext, type Page } from "@playwright/test";

const fixture = "http://127.0.0.1:4100";
const alice = "00000000-0000-0000-0000-000000000001";
const bob = "00000000-0000-0000-0000-000000000002";

async function signIn(context: BrowserContext, userId = alice) {
  const response = await context.request.post(`${fixture}/__test/session`, {
    data: { user_id: userId },
  });
  const session = await response.json();
  await context.addCookies([
    {
      name: "sb-127-auth-token",
      value: `base64-${Buffer.from(JSON.stringify(session)).toString("base64url")}`,
      url: "http://127.0.0.1:3000",
      sameSite: "Lax",
    },
  ]);
}
async function openDashboard(page: Page) {
  // Only the external market widget is stubbed here; portfolio/trading requests
  // go through Next's real proxy, FastAPI and the loopback Supabase fixture.
  await page.route("**/api/market/prices", (route) =>
    route.fulfill({
      json: { "BTC-GBP": 50000, "ETH-GBP": 3000, "SOL-GBP": 100 },
    }),
  );
  await page.goto("/dashboard");
}
const summary = (page: Page) =>
  page.getByRole("region", { name: "Portfolio summary" });

test.beforeEach(async ({ request }) => {
  await request.post(`${fixture}/__test/reset`);
});

test("health completing first never displays £0 or -100% while the portfolio loads", async ({
  page,
  context,
  request,
}) => {
  await signIn(context);
  await request.post(`${fixture}/__test/settings`, { data: { delay: 1.5 } });
  await openDashboard(page);
  await expect(
    page.getByText("● Engine Online", { exact: true }),
  ).toBeVisible();
  await expect(summary(page)).toContainText("Loading...");
  await expect(summary(page)).not.toContainText("£0.00");
  await expect(page.getByText("-100.00%", { exact: true })).toHaveCount(0);
  await expect(summary(page)).toContainText("£10,000.00");
  await expect(
    page.getByRole("region", { name: "Portfolio equity", exact: true }),
  ).toContainText("£10,000.00");
  await expect(
    page.getByRole("button", { name: "Run Paper Trade", exact: true }),
  ).toBeEnabled();
});

test("Run Paper Trade evaluates HOLD and BUY, saves the ledger, and refreshes both charts", async ({
  page,
  context,
  request,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await signIn(context);
  await openDashboard(page);
  const run = page.getByRole("button", {
    name: "Run Paper Trade",
    exact: true,
  });
  await expect(run).toBeEnabled();
  await run.click();
  await expect(page.getByText(/HOLD: No paper trade executed/)).toBeVisible();
  await request.post(`${fixture}/__test/settings`, { data: { action: "BUY" } });
  await expect(run).toBeEnabled();
  await run.click();
  await expect(page.getByText(/Paper BUY executed for BTC-GBP/)).toBeVisible();
  await expect(summary(page)).toContainText("£9,900.00");
  await expect(summary(page)).toContainText("£10,000.00");
  await expect(
    page.getByRole("region", { name: "Portfolio equity", exact: true }),
  ).toContainText("£10,000.00");
  await expect(
    page
      .getByRole("region", { name: "Portfolio performance", exact: true })
      .locator(".recharts-line-curve"),
  ).toHaveCount(1);
  await expect(
    page
      .getByRole("region", { name: "Portfolio equity", exact: true })
      .locator(".recharts-area-curve"),
  ).toHaveCount(1);
  await expect(page.getByText("\u00c2\u00a3")).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("storage errors remain visible, preserve last-known values and do not show executed", async ({
  page,
  context,
  request,
}) => {
  await signIn(context);
  await openDashboard(page);
  await expect(summary(page)).toContainText("£10,000.00");
  await request.post(`${fixture}/__test/settings`, {
    data: { action: "BUY", fail_table: "paper_trade_logs" },
  });
  await page
    .getByRole("button", { name: "Run Paper Trade", exact: true })
    .click();
  await expect(page.getByText(/Portfolio unavailable:/)).toBeVisible();
  await expect(summary(page)).toContainText("£10,000.00");
  await expect(
    page.getByRole("button", { name: "Run Paper Trade", exact: true }),
  ).toBeDisabled();
  await expect(page.getByText(/Paper BUY executed/)).toHaveCount(0);
});

test("history reads the latest 100 owner snapshots and excludes other users", async ({
  page,
  context,
  request,
}) => {
  await request.post(`${fixture}/__test/seed-history`);
  await signIn(context);
  const historyRequest = page.waitForRequest((request) =>
    request.url().includes("/rest/v1/portfolio_history"),
  );
  await openDashboard(page);
  const query = new URL((await historyRequest).url()).searchParams;
  expect(query.get("user_id")).toBe(`eq.${alice}`);
  expect(query.get("order")).toContain("created_at.desc");
  expect(query.get("limit")).toBe("100");
  await expect(
    page.getByRole("region", { name: "Portfolio equity", exact: true }),
  ).toContainText("101");
  await expect(page.getByText(/999,999/)).toHaveCount(0);
  await context.clearCookies();
  await signIn(context, bob);
  await page.reload();
  await expect(summary(page)).toContainText("£10,000.00");
  await expect(
    page.getByRole("region", { name: "Portfolio equity", exact: true }),
  ).toContainText("101");
});

test("auto-trader starts, stops and respects emergency lock and reset", async ({
  page,
  context,
}) => {
  await signIn(context);
  await openDashboard(page);
  const start = page.getByRole("button", {
    name: "Start Auto-Trader",
    exact: true,
  });
  await expect(start).toBeEnabled();
  await start.click();
  await expect(page.getByText("● RUNNING", { exact: true })).toBeVisible();
  await page
    .getByRole("button", { name: "Stop Auto-Trader", exact: true })
    .click();
  await expect(page.getByText("● STOPPED", { exact: true })).toBeVisible();
  await page
    .getByRole("button", { name: "Emergency Stop", exact: true })
    .click();
  await expect(
    page.getByText("● SAFETY LOCKED", { exact: true }),
  ).toBeVisible();
  await expect(start).toBeDisabled();
  await expect(
    page.getByRole("button", { name: "Run Paper Trade", exact: true }),
  ).toBeDisabled();
  await page
    .getByRole("button", { name: "Reset Emergency Stop", exact: true })
    .click();
  await expect(page.getByText("● STOPPED", { exact: true })).toBeVisible();
  await expect(start).toBeEnabled();
});

test("unauthenticated dashboard requests never execute a paper trade", async ({
  page,
}) => {
  await openDashboard(page);
  await expect(
    page.getByText(/Please sign in to view your paper portfolio/).first(),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Run Paper Trade", exact: true }),
  ).toBeDisabled();
  const response = await page.request.post("/api/trading/run-paper");
  expect(response.status()).toBe(401);
});

test("unavailable engine health is visible and locks paper execution", async ({
  page,
  context,
  request,
}) => {
  await signIn(context);
  await request.post(`${fixture}/__test/settings`, {
    data: { health_error: true },
  });
  await openDashboard(page);
  await expect(
    page.getByText("● Engine Offline", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Run Paper Trade", exact: true }),
  ).toBeDisabled();
  await expect(summary(page)).toContainText("£10,000.00");
});
