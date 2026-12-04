import type { Page } from "@playwright/test";

/**
 * Sign in as one of the demo tenant's people.
 *
 * The door is in the browser-test harness (`services/api/tests/support/e2e_server.py`),
 * not in the product: it starts a session and sends the browser to the workspace.
 */
export async function signInAs(page: Page, email: string): Promise<void> {
  await page.goto(`${SIGN_IN_PATH}?email=${encodeURIComponent(email)}`);
}

export const SIGN_IN_PATH = "/api/v1/test/sign-in";

type Cookie = { name: string; value: string };

/**
 * The headers a test's own API call needs: the workspace and its CSRF token.
 *
 * The sign-in cookies are named after the workspace (`ar_csrf_<slug>`), and an API call
 * names the same workspace in a header. A page does both by itself; a call made by the
 * test has to.
 */
export function apiHeaders(cookies: Cookie[]): Record<string, string> {
  const named = cookies.find((cookie) => cookie.name.startsWith("ar_csrf_"));
  if (named) {
    return {
      "x-csrf-token": named.value,
      "x-ar-tenant": named.name.slice("ar_csrf_".length),
    };
  }
  const plain = cookies.find((cookie) => cookie.name === "ar_csrf");
  return plain ? { "x-csrf-token": plain.value } : {};
}
