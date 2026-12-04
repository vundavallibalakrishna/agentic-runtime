import { HttpResponse, http } from "msw";
import { NextRequest } from "next/server";
import { describe, expect, it } from "vitest";

import { server } from "@/test/server";

import { config, PAGE_PATH, proxy, routeOf } from "./proxy";

const pages = new RegExp(`^${PAGE_PATH}$`);
const ORIGIN = "http://localhost:3000";

function meta(soleSlug: string) {
  server.use(
    http.get("*/api/v1/meta", ({ request }) =>
      HttpResponse.json({
        workspace: { slug: "", known: false, name: "", soleSlug },
        sawTenant: request.headers.get("x-ar-tenant"),
      }),
    ),
  );
}

function ask(path: string, headers: Record<string, string> = {}) {
  return proxy(new NextRequest(`${ORIGIN}${path}`, { headers }));
}

function location(response: Response): string {
  return (response.headers.get("location") ?? "").replace(ORIGIN, "");
}

function rewritten(response: Response): string {
  return (response.headers.get("x-middleware-rewrite") ?? "").replace(ORIGIN, "");
}

describe("the proxy matcher", () => {
  it("is the literal the proxy file exports", () => {
    expect(config.matcher).toContain(PAGE_PATH);
    expect(config.matcher).toContain("/t/:path*");
    expect(config.matcher).toContain("/widget/:path*");
  });

  it("runs on pages and leaves the API, static files and the health check alone", () => {
    for (const path of ["/chat", "/login", "/reviews", "/review/token", "/t/acme/chat", "/"]) {
      expect(pages.test(path), path).toBe(true);
    }
    for (const path of [
      "/api/v1/meta",
      "/v1/agents/a/run",
      "/_next/static/a.js",
      "/favicon.ico",
      "/healthz",
      "/widget.js",
      "/.well-known/agent.json",
    ]) {
      expect(pages.test(path), path).toBe(false);
    }
  });
});

describe("what the proxy does with a page address", () => {
  it("renders a workspace page from the route without the workspace", () => {
    expect(routeOf("/t/acme/chat")).toEqual({
      kind: "workspace",
      slug: "acme",
      page: "/chat",
      signIn: true,
    });
    expect(routeOf("/t/acme")).toEqual({
      kind: "workspace",
      slug: "acme",
      page: "/",
      signIn: true,
    });
    expect(routeOf("/t/acme/reviews/1")).toMatchObject({ page: "/reviews/1", signIn: true });
    expect(routeOf("/t/acme/documents/a.b")).toMatchObject({ kind: "workspace", signIn: true });
  });

  it("opens a workspace's sign-in pages to a person who is signed out", () => {
    for (const page of [
      "/login",
      "/forgot-password",
      "/reset-password",
      "/invite",
      "/guest",
      "/guest/portal",
    ]) {
      expect(routeOf(`/t/acme${page}`), page).toEqual({
        kind: "workspace",
        slug: "acme",
        page,
        signIn: false,
      });
    }
    expect(routeOf("/t/acme/guests")).toMatchObject({ signIn: true });
    expect(routeOf("/t/acme/login-history")).toMatchObject({ signIn: true });
  });

  it("leaves the pages that belong to no workspace where they are", () => {
    expect(routeOf("/widget/abc")).toEqual({ kind: "widget" });
    for (const path of ["/review/token", "/developer-guide", "/select-tenant"]) {
      expect(routeOf(path), path).toEqual({ kind: "open" });
    }
    expect(routeOf("/t/acme/review/token")).toEqual({ kind: "bare", page: "/review/token" });
    expect(routeOf("/t/acme/select-tenant")).toEqual({ kind: "bare", page: "/select-tenant" });
  });

  it("asks which workspace when the address names none", () => {
    for (const path of ["/", "/chat", "/login", "/admin/users", "/reset-password", "/reviews"]) {
      expect(routeOf(path), path).toEqual({ kind: "find" });
    }
    // A bare /review is not a link, and /reviews is the signed-in queue.
    expect(routeOf("/review")).toEqual({ kind: "open" });
    expect(routeOf("/t")).toEqual({ kind: "choose" });
    expect(routeOf("/t/Not_A_Slug/chat")).toEqual({ kind: "choose" });
  });
});

describe("the proxy", () => {
  it("sends an address with no workspace to the install's only one, query kept", async () => {
    meta("acme");
    expect(location(await ask("/reset-password?token=abc"))).toBe(
      "/t/acme/reset-password?token=abc",
    );
    expect(location(await ask("/"))).toBe("/t/acme");
  });

  it("sends it to the workspace form when the install has several", async () => {
    meta("");
    expect(location(await ask("/admin/users?tab=2"))).toBe(
      `/select-tenant?next=${encodeURIComponent("/admin/users?tab=2")}`,
    );
  });

  it("sends it to the workspace form when the API cannot be asked", async () => {
    server.use(http.get("*/api/v1/meta", () => HttpResponse.error()));
    expect(location(await ask("/chat"))).toBe(`/select-tenant?next=${encodeURIComponent("/chat")}`);
  });

  it("keeps a link followed from a workspace page inside that workspace", async () => {
    meta("");
    const response = await ask("/agents/1", { referer: `${ORIGIN}/t/acme/chat` });
    expect(location(response)).toBe("/t/acme/agents/1");
  });

  it("renders a workspace's sign-in page without a session", async () => {
    const response = await ask("/t/acme/login?return_to=%2Fchat");
    expect(rewritten(response)).toBe("/login?return_to=%2Fchat");
    expect(response.headers.get("x-middleware-request-x-ar-tenant")).toBe("acme");
  });

  it("sends a visitor with no session for that workspace to its sign-in", async () => {
    // A session for another workspace, or the plain cookie, is not one for this.
    const response = await ask("/t/acme/chat", {
      cookie: "ar_session=plain; ar_session_other=theirs",
    });
    expect(location(response)).toBe("/t/acme/login");
  });

  it("checks the workspace's own session with the API, naming the workspace", async () => {
    let sent: { tenant: string | null; cookie: string | null } | null = null;
    server.use(
      http.get("*/api/v1/auth/session", ({ request }) => {
        sent = {
          tenant: request.headers.get("x-ar-tenant"),
          cookie: request.headers.get("cookie"),
        };
        return HttpResponse.json({});
      }),
    );
    const response = await ask("/t/acme/admin/users", { cookie: "ar_session_acme=mine" });
    expect(rewritten(response)).toBe("/admin/users");
    expect(response.headers.get("cache-control")).toBe("no-store");
    expect(sent).toEqual({ tenant: "acme", cookie: "ar_session_acme=mine" });
  });

  it("sends a refused session to that workspace's sign-in", async () => {
    server.use(http.get("*/api/v1/auth/session", () => HttpResponse.json({}, { status: 401 })));
    const response = await ask("/t/acme/chat", { cookie: "ar_session_acme=stale" });
    expect(location(response)).toBe("/t/acme/login");
  });

  it("takes the workspace off an address that has none", async () => {
    expect(location(await ask("/t/acme/review/token?x=1"))).toBe("/review/token?x=1");
    expect(location(await ask("/t/Not_A_Slug/chat"))).toBe("/select-tenant");
  });
});
