import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { server } from "@/test/server";

import { proxyApi } from "./api-proxy";
import { refererSlug } from "./tenant";

function seen(): { tenant: string | null } {
  const got: { tenant: string | null } = { tenant: null };
  server.use(
    http.get("*/api/v1/files/1/content", ({ request }) => {
      got.tenant = request.headers.get("x-ar-tenant");
      return HttpResponse.json({ ok: true });
    }),
  );
  return got;
}

const URL_ = "http://localhost:3000/api/v1/files/1/content";

describe("the workspace of a forwarded API request", () => {
  it("is read from the referring page's address", () => {
    expect(refererSlug("http://localhost:3000/t/acme/chat?x=1")).toBe("acme");
    expect(refererSlug("http://localhost:3000/chat")).toBe("");
    expect(refererSlug("http://localhost:3000/t/Not_A_Slug/chat")).toBe("");
    expect(refererSlug("not a url")).toBe("");
    expect(refererSlug(null)).toBe("");
  });

  it("is added when the request names none", async () => {
    const got = seen();
    const request = new Request(URL_, {
      headers: { referer: "http://localhost:3000/t/acme/documents/1" },
    });
    await proxyApi(request, "/api/v1/files/1/content");
    expect(got.tenant).toBe("acme");
  });

  it("never replaces the one the request sent", async () => {
    const got = seen();
    const request = new Request(URL_, {
      headers: { referer: "http://localhost:3000/t/acme/chat", "x-ar-tenant": "other" },
    });
    await proxyApi(request, "/api/v1/files/1/content");
    expect(got.tenant).toBe("other");
  });

  it("is left out when the referring page is under no workspace", async () => {
    const got = seen();
    await proxyApi(
      new Request(URL_, { headers: { referer: "http://localhost:3000/widget/abc" } }),
      "/api/v1/files/1/content",
    );
    expect(got.tenant).toBeNull();
    await proxyApi(new Request(URL_), "/api/v1/files/1/content");
    expect(got.tenant).toBeNull();
  });
});
