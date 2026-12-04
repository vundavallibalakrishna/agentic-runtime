import AxeBuilder from "@axe-core/playwright";
import messages from "../src/messages/en.json";
import { expect, type Page, test } from "./support/harness";
import { signInAs } from "./support/sign-in";

const shots = process.env.E2E_SCREENSHOT_DIR ?? "../../docs/testing/m12";

test.describe.configure({ mode: "serial" });
test.use({ locale: "en-US", video: "on" });
test.setTimeout(180_000);

async function signIn(page: Page) {
  await page.goto("/login", { waitUntil: "domcontentloaded" });
  await signInAs(page, "admin@dev.local");
  await expect(page.getByRole("heading", { name: "Chat" })).toBeVisible({ timeout: 20_000 });
}

async function postJson(page: Page, path: string, body: unknown) {
  return page.evaluate(
    async ({ path: target, body: payload }) => {
      const match = document.cookie.match(/(?:^|; )ar_csrf(?:_[a-z0-9-]+)?=([^;]*)/);
      const token = match?.[1] ? decodeURIComponent(match[1]) : "";
      const response = await fetch(target, {
        method: "POST",
        credentials: "include",
        headers: { "content-type": "application/json", "x-csrf-token": token },
        body: JSON.stringify(payload),
      });
      return { ok: response.ok, status: response.status, text: await response.text() };
    },
    { path, body },
  );
}

async function capture(page: Page, name: string) {
  for (const theme of ["light", "dark"] as const) {
    for (const size of [
      { width: 1280, height: 800, label: "desktop" },
      { width: 375, height: 812, label: "mobile" },
    ]) {
      await page.setViewportSize({ width: size.width, height: size.height });
      await page.evaluate((choice) => {
        localStorage.setItem("ar-theme", choice);
        document.documentElement.classList.toggle("dark", choice === "dark");
        document.documentElement.style.colorScheme = choice;
      }, theme);
      await page.screenshot({
        path: `${shots}/${size.label}-${theme}-${name}.png`,
        fullPage: true,
      });
    }
  }
  await page.setViewportSize({ width: 1280, height: 800 });
}

test("usage charts, quotas, and a blocked chat stay accessible", async ({ page }) => {
  let created = "";
  try {
    await signIn(page);
    await page.goto("/admin/usage");
    await expect(page.getByRole("heading", { name: "Usage" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Export CSV" })).toBeVisible();
    const report = page.getByRole("region", { name: "Usage report", exact: true });
    await expect(report.getByRole("term").filter({ hasText: /^Quantity$/ })).toBeVisible({
      timeout: 20_000,
    });
    await expect(report.getByRole("term").filter({ hasText: /^Cost$/ })).toBeVisible();
    await expect(report.getByRole("definition")).toHaveCount(3);
    await capture(page, "usage");

    await page.goto("/admin/quotas");
    await expect(page.getByRole("heading", { name: "Quotas" })).toBeVisible();
    await expect(
      page.getByRole("heading", { name: "Model tokens · Day", exact: true }).first(),
    ).toBeVisible();
    const quotaForm = page
      .getByRole("complementary")
      .filter({ has: page.getByRole("heading", { name: "Add a quota", exact: true }) });
    await expect(quotaForm.getByLabel("When full", { exact: true })).toHaveCount(0);
    await page.getByRole("button", { name: "Advanced" }).click();
    await expect(quotaForm.getByLabel("When full", { exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Simple" }).click();

    const agent = await postJson(page, "/api/v1/agents", {
      slug: `quota-probe-${Date.now().toString(36)}`,
      name: "Quota probe",
      description: "Shows a blocked chat without stopping other agents.",
    });
    expect(agent.ok, agent.text).toBeTruthy();
    const agentId = (JSON.parse(agent.text) as { id: string }).id;
    const published = await postJson(page, `/api/v1/agents/${agentId}:publish`, {
      changeNote: "quota probe",
    });
    expect(published.ok, published.text).toBeTruthy();
    const quota = await postJson(page, "/api/v1/quotas", {
      scopeType: "agent",
      scopeId: agentId,
      metric: "model_tokens",
      period: "day",
      limitValue: 0,
      action: "block",
      warnAtPct: 80,
    });
    expect(quota.ok, quota.text).toBeTruthy();
    created = (JSON.parse(quota.text) as { id: string }).id;
    await page.reload();
    await expect(page.getByText("0 / 0")).toBeVisible();
    await capture(page, "quotas");

    await page.getByRole("button", { name: "Dev Admin" }).click();
    await page.getByRole("menuitem", { name: "Profile" }).click();
    await expect(page.getByRole("heading", { name: "My usage" })).toBeVisible();
    await capture(page, "profile");

    await page.goto("/chat");
    await page.getByText("Chat options", { exact: true }).click();
    await page.getByRole("button", { name: /^Agent:/ }).click();
    const agentPicker = page.getByRole("dialog", { name: "Agent", exact: true });
    await agentPicker.getByRole("searchbox").fill("Quota probe");
    await agentPicker.getByText("Quota probe", { exact: true }).click();
    const previous = page.url();
    await page
      .getByRole("complementary", { name: "Conversations", exact: true })
      .getByRole("button", { name: "New chat", exact: true })
      .first()
      .click();
    await expect.poll(() => page.url(), { timeout: 20_000 }).not.toBe(previous);
    await page.getByLabel("Message").fill("Show the weekly numbers");
    await page.getByRole("button", { name: "Send" }).click();
    const blocked = page.getByRole("alert").filter({ hasText: "Quota reached" });
    await expect(blocked).toBeVisible({ timeout: 20_000 });
    await expect(blocked).toContainText("is 0");
    await capture(page, "blocked");

    const result = await new AxeBuilder({ page }).analyze();
    expect(result.violations).toEqual([]);
  } finally {
    if (created) {
      await page.goto("/admin/quotas");
      await page
        .getByRole("searchbox", { name: messages.quotas.search, exact: true })
        .fill(created);
      const card = page.locator("li").filter({ hasText: created });
      await card.getByRole("button", { name: /^Remove quota / }).click();
      await page
        .getByRole("dialog")
        .getByRole("button", { name: messages.quotas.removeConfirm, exact: true })
        .click();
      await expect(page.getByText(messages.quotas.removed, { exact: true })).toBeVisible();
    }
  }
});
