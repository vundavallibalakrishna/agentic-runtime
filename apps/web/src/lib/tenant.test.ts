import { afterEach, describe, expect, it } from "vitest";

import {
  csrfCookieName,
  csrfToken,
  currentSlug,
  isSlug,
  safeReturnTo,
  sessionCookieName,
  slugOfPath,
  stripTenant,
  tenantHeaders,
  tenantPath,
  workspaceEntry,
} from "./tenant";

afterEach(() => {
  window.history.replaceState(null, "", "/");
  // biome-ignore lint/suspicious/noDocumentCookie: the test clears what it set.
  document.cookie = "ar_csrf_acme=; Max-Age=0; path=/";
  // biome-ignore lint/suspicious/noDocumentCookie: the test clears what it set.
  document.cookie = "ar_csrf=; Max-Age=0; path=/";
});

describe("a workspace name", () => {
  it("is 3 to 50 lower-case letters, digits and inner hyphens", () => {
    expect(isSlug("acme")).toBe(true);
    expect(isSlug("a-1")).toBe(true);
    expect(isSlug("a".repeat(50))).toBe(true);
    expect(isSlug("ab")).toBe(false);
    expect(isSlug("a".repeat(51))).toBe(false);
    expect(isSlug("Acme")).toBe(false);
    expect(isSlug("-acme")).toBe(false);
    expect(isSlug("acme-")).toBe(false);
    expect(isSlug("ac_me")).toBe(false);
    expect(isSlug("ac.me")).toBe(false);
  });
});

describe("the workspace in a page path", () => {
  it("is read from /t/<slug>", () => {
    expect(slugOfPath("/t/acme/chat")).toBe("acme");
    expect(slugOfPath("/t/acme")).toBe("acme");
    expect(slugOfPath("/t/acme?x=1")).toBe("acme");
    expect(slugOfPath("/chat")).toBe("");
    expect(slugOfPath("/t")).toBe("");
    expect(slugOfPath("/t/")).toBe("");
    expect(slugOfPath("/t/Not_A_Slug/chat")).toBe("");
    expect(slugOfPath("/tools")).toBe("");
    expect(slugOfPath("/team/acme/chat")).toBe("");
  });

  it("is taken off to give the page path", () => {
    expect(stripTenant("/t/acme/chat")).toBe("/chat");
    expect(stripTenant("/t/acme/admin/users")).toBe("/admin/users");
    expect(stripTenant("/t/acme")).toBe("/");
    expect(stripTenant("/t/acme/")).toBe("/");
    expect(stripTenant("/chat")).toBe("/chat");
    expect(stripTenant("/tools")).toBe("/tools");
  });
});

describe("tenantPath", () => {
  it("puts an in-app path under the workspace", () => {
    expect(tenantPath("acme", "/chat")).toBe("/t/acme/chat");
    expect(tenantPath("acme", "/chat?agent=desk")).toBe("/t/acme/chat?agent=desk");
    expect(tenantPath("acme", "/documents/1#p2")).toBe("/t/acme/documents/1#p2");
    expect(tenantPath("acme", "/")).toBe("/t/acme");
    expect(tenantPath("acme", "/reviews")).toBe("/t/acme/reviews");
  });

  it("leaves every other address as it came", () => {
    for (const path of [
      "/t/acme/chat",
      "/t/other/chat",
      "https://example.com/chat",
      "//example.com/chat",
      "mailto:a@example.com",
      "#main-content",
      "?note=a2a",
      "/api/v1/files/1/content",
      "/v1/openapi.json",
      "/widget/123",
      "/review/token",
      "/developer-guide",
      "/select-tenant",
      "/_next/static/a.js",
      "/widget.js",
      "/favicon.ico",
    ]) {
      expect(tenantPath("acme", path)).toBe(path);
    }
  });

  it("does nothing without a workspace", () => {
    expect(tenantPath("", "/chat")).toBe("/chat");
  });
});

describe("the current workspace", () => {
  it("comes from the page address", () => {
    expect(currentSlug()).toBe("");
    expect(tenantHeaders()).toEqual({});
    window.history.replaceState(null, "", "/t/acme/chat");
    expect(currentSlug()).toBe("acme");
    expect(tenantHeaders()).toEqual({ "x-ar-tenant": "acme" });
    expect(tenantHeaders("other")).toEqual({ "x-ar-tenant": "other" });
    expect(tenantHeaders("")).toEqual({});
  });

  it("names its own cookies", () => {
    expect(csrfCookieName("acme")).toBe("ar_csrf_acme");
    expect(csrfCookieName("")).toBe("ar_csrf");
    expect(sessionCookieName("acme")).toBe("ar_session_acme");
    expect(sessionCookieName("")).toBe("ar_session");
  });

  it("reads the CSRF token of its own cookie only", () => {
    // biome-ignore lint/suspicious/noDocumentCookie: jsdom has no Cookie Store.
    document.cookie = "ar_csrf_acme=for-acme; path=/";
    // biome-ignore lint/suspicious/noDocumentCookie: jsdom has no Cookie Store.
    document.cookie = "ar_csrf=plain; path=/";
    expect(csrfToken("acme")).toBe("for-acme");
    expect(csrfToken("")).toBe("plain");
    expect(csrfToken("other")).toBe("");
  });
});

describe("where a person lands", () => {
  it("after sign-in is a local path inside the same workspace", () => {
    expect(safeReturnTo("/agents/1", "acme")).toBe("/t/acme/agents/1");
    expect(safeReturnTo("/t/acme/agents/1", "acme")).toBe("/t/acme/agents/1");
    expect(safeReturnTo(null, "acme")).toBe("/t/acme");
    expect(safeReturnTo("https://example.com", "acme")).toBe("/t/acme");
    expect(safeReturnTo("//example.com", "acme")).toBe("/t/acme");
    expect(safeReturnTo("/t/other/agents/1", "acme")).toBe("/t/acme");
  });

  it("after naming a workspace is the page first asked for, or sign-in", () => {
    expect(workspaceEntry("acme", null)).toBe("/t/acme/login");
    expect(workspaceEntry("acme", "/admin/users?tab=1")).toBe("/t/acme/admin/users?tab=1");
    expect(workspaceEntry("acme", "/t/other/chat")).toBe("/t/acme/chat");
    expect(workspaceEntry("acme", "https://example.com/")).toBe("/t/acme/login");
    expect(workspaceEntry("acme", "//example.com/")).toBe("/t/acme/login");
    expect(workspaceEntry("acme", "/api/v1/meta")).toBe("/t/acme/login");
  });
});
