import { type NextRequest, NextResponse } from "next/server";
import { apiOrigin } from "@/lib/api-origin";
import { gateTtlMs, isPrefetch, SessionGate, type SessionProbe } from "@/lib/session-gate";
import {
  isBarePath,
  isSlug,
  isWorkspacePath,
  refererSlug,
  sessionCookieName,
  slugOfPath,
  stripTenant,
  TENANT_HEADER,
  TENANT_PREFIX,
  tenantPath,
} from "@/lib/tenant";
import { exactOrigins } from "@/lib/widget-origins";

// The embedding allowlist for the widget: a per-integration policy decides which origins
// may frame it; an unavailable policy fails closed.
async function widgetResponse(request: NextRequest): Promise<NextResponse> {
  const response = NextResponse.next();
  let origins: string[] = [];
  const integrationId = request.nextUrl.pathname.split("/")[2];
  if (integrationId && /^[0-9a-f-]{36}$/i.test(integrationId)) {
    try {
      const policy = await fetch(`${apiOrigin()}/api/v1/widget/integrations/${integrationId}`, {
        cache: "no-store",
        signal: AbortSignal.timeout(5000),
      });
      if (policy.ok) origins = exactOrigins((await policy.json()).allowedOrigins);
    } catch {
      // An unavailable policy fails closed; it never widens the embedding allowlist.
    }
  }
  response.headers.set(
    "Content-Security-Policy",
    `frame-ancestors ${origins.join(" ") || "'none'"}`,
  );
  response.headers.set("Cache-Control", "no-store");
  response.headers.set("Referrer-Policy", "no-referrer");
  return response;
}

// The session gate: a workspace page is not sent to a browser that is not signed in to
// that workspace (M38b-T05d). A missing session cookie is a hard redirect to sign-in. A
// present cookie is confirmed against the API at most once per AR_SESSION_GATE_TTL_S;
// concurrent requests share that confirmation. A Next.js prefetch does not start an API
// call. A 401 redirects. A 429, a 5xx, or an unreachable API fails open so the client can
// show a retry instead of treating the person as signed out.
const gate = new SessionGate(gateTtlMs(process.env.AR_SESSION_GATE_TTL_S));

/** What the proxy does with one page address. */
type Route =
  | { kind: "widget" }
  // A page that belongs to no workspace: a token page, the guide, the workspace form.
  | { kind: "open" }
  // A workspace page: `page` is the route that renders it.
  | { kind: "workspace"; slug: string; page: string; signIn: boolean }
  // An address that put a workspace in front of a page that has none.
  | { kind: "bare"; page: string }
  // `/t/...` with no usable workspace name.
  | { kind: "choose" }
  // A workspace page addressed without its workspace.
  | { kind: "find" };

// Under a workspace, these are open to a person who is not signed in.
const SIGNED_OUT = /^\/(?:login|forgot-password|reset-password|invite|guest)(?:\/|$)/;

export function routeOf(pathname: string): Route {
  if (pathname === "/widget" || pathname.startsWith("/widget/")) return { kind: "widget" };
  const slug = slugOfPath(pathname);
  if (slug) {
    const page = stripTenant(pathname);
    if (isBarePath(page)) return { kind: "bare", page };
    return { kind: "workspace", slug, page, signIn: !SIGNED_OUT.test(page) };
  }
  if (pathname === TENANT_PREFIX || pathname.startsWith(`${TENANT_PREFIX}/`)) {
    return { kind: "choose" };
  }
  return isWorkspacePath(pathname) ? { kind: "find" } : { kind: "open" };
}

function redirectTo(request: NextRequest, path: string): NextResponse {
  return NextResponse.redirect(new URL(path, request.url));
}

async function probeSession(request: NextRequest, slug: string): Promise<SessionProbe> {
  const checked = await fetch(`${apiOrigin()}/api/v1/auth/session`, {
    headers: { cookie: request.headers.get("cookie") ?? "", [TENANT_HEADER]: slug },
    cache: "no-store",
    signal: AbortSignal.timeout(5000),
  });
  try {
    if (checked.status === 401) return "anonymous";
    if (checked.ok) return "valid";
    return "unknown";
  } finally {
    await checked.body?.cancel().catch(() => undefined);
  }
}

async function signedIn(request: NextRequest, slug: string): Promise<boolean> {
  const session = request.cookies.get(sessionCookieName(slug))?.value;
  try {
    // The workspace is part of the key: a session confirmed for one is not one for another.
    const verdict = await gate.decide(
      session ? `${slug}:${session}` : undefined,
      isPrefetch(request.headers),
      () => probeSession(request, slug),
    );
    return verdict === "allow";
  } catch {
    // The API is unreachable; the client falls back to the error page rather than lock out.
    return true;
  }
}

// The page files have no workspace in their path. The address keeps it; the route that
// renders is the same page without it, told which workspace through a request header.
function render(request: NextRequest, slug: string, page: string): NextResponse {
  const target = request.nextUrl.clone();
  target.pathname = page;
  const headers = new Headers(request.headers);
  headers.set(TENANT_HEADER, slug);
  const response = NextResponse.rewrite(target, { request: { headers } });
  response.headers.set("Cache-Control", "no-store");
  return response;
}

/** The install's only workspace, or "" when it has several, none, or the API is down. */
async function soleSlug(): Promise<string> {
  try {
    const meta = await fetch(`${apiOrigin()}/api/v1/meta`, {
      cache: "no-store",
      signal: AbortSignal.timeout(5000),
    });
    if (!meta.ok) return "";
    const body = (await meta.json()) as { workspace?: { soleSlug?: unknown } };
    const slug = body.workspace?.soleSlug;
    return typeof slug === "string" && isSlug(slug) ? slug : "";
  } catch {
    return "";
  }
}

export async function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  const route = routeOf(pathname);
  if (route.kind === "widget") return widgetResponse(request);
  if (route.kind === "open") return NextResponse.next();
  if (route.kind === "bare") return redirectTo(request, `${route.page}${search}`);
  if (route.kind === "choose") return redirectTo(request, "/select-tenant");
  if (route.kind === "workspace") {
    if (route.signIn && !(await signedIn(request, route.slug))) {
      return redirectTo(request, tenantPath(route.slug, "/login"));
    }
    return render(request, route.slug, route.page);
  }
  // No workspace in the address. A link followed from a workspace page stays in it; an
  // install with one workspace has only one answer; otherwise the person names it.
  const slug = refererSlug(request.headers.get("referer")) || (await soleSlug());
  if (slug) return redirectTo(request, `${tenantPath(slug, pathname)}${search}`);
  return redirectTo(request, `/select-tenant?next=${encodeURIComponent(`${pathname}${search}`)}`);
}

// Every page address runs through the proxy. Left out: the API, static files and the
// health check. Everything under /t is listed on its own so a page path with a dot in
// it is still served.
export const PAGE_PATH = "/((?!api/|v1/|_next/|favicon.ico|healthz|\\.well-known/|.*\\.).*)";

// The matcher has to be a string literal. A variable here is ignored and the
// proxy would run on every path, including the API and the health check.
export const config = {
  matcher: [
    "/widget/:path*",
    "/t/:path*",
    "/((?!api/|v1/|_next/|favicon.ico|healthz|\\.well-known/|.*\\.).*)",
  ],
};
