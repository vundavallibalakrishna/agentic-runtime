/**
 * The workspace in a page address: `/t/<slug>/chat`.
 *
 * API addresses carry no workspace. Each API request names it in a header, and the
 * session cookies are named per workspace, so one browser can hold several sign-ins.
 */
export const TENANT_PREFIX = "/t";
export const TENANT_HEADER = "x-ar-tenant";

/** The same shape the API and the database accept: 3 to 50 characters. */
const SLUG_PATTERN = /^[a-z0-9][a-z0-9-]{1,48}[a-z0-9]$/;

export function isSlug(value: string): boolean {
  return SLUG_PATTERN.test(value);
}

/** The workspace a page path is under, or "" when it is under none. */
export function slugOfPath(pathname: string): string {
  if (!pathname.startsWith(`${TENANT_PREFIX}/`)) return "";
  const slug = pathname.slice(TENANT_PREFIX.length + 1).split(/[/?#]/, 1)[0] ?? "";
  return isSlug(slug) ? slug : "";
}

/**
 * The workspace of the page a request came from, read from its `Referer`.
 *
 * A plain link, an image or a download cannot set a header, so the page address
 * names the workspace for it. "" when the referring page is under no workspace.
 */
export function refererSlug(referer: string | null): string {
  if (!referer) return "";
  try {
    return slugOfPath(new URL(referer).pathname);
  } catch {
    return "";
  }
}

/** The page path without the workspace. Always starts with "/". */
export function stripTenant(pathname: string): string {
  const slug = slugOfPath(pathname);
  if (!slug) return pathname.startsWith("/") ? pathname : `/${pathname}`;
  const rest = pathname.slice(TENANT_PREFIX.length + 1 + slug.length);
  return rest.startsWith("/") ? rest : `/${rest}`;
}

// Addresses that belong to no workspace: the API, and pages opened by a token or by anyone.
const BARE =
  /^\/(?:api|v1|_next|widget|review|developer-guide|select-tenant|healthz|\.well-known)(?:[/?#]|$)/;
const FILE = /\.[a-z0-9]+$/i;

/** True for an address that belongs to no workspace, whatever is put in front of it. */
export function isBarePath(path: string): boolean {
  return BARE.test(path);
}

/** True for an in-app page path that should carry the workspace. */
export function isWorkspacePath(path: string): boolean {
  if (!path.startsWith("/") || path.startsWith("//")) return false;
  if (isBarePath(path)) return false;
  const pathname = path.split(/[?#]/, 1)[0] ?? "";
  return !FILE.test(pathname);
}

/** Put an in-app path under a workspace. Anything else is returned as it came. */
export function tenantPath(slug: string, path: string): string {
  if (!slug || !isWorkspacePath(path) || slugOfPath(path)) return path;
  return `${TENANT_PREFIX}/${slug}${path === "/" ? "" : path}`;
}

/** The workspace of the page in the browser. "" on the server. */
export function currentSlug(): string {
  if (typeof window === "undefined") return "";
  return slugOfPath(window.location.pathname);
}

export function tenantHeaders(slug: string = currentSlug()): Record<string, string> {
  return slug ? { [TENANT_HEADER]: slug } : {};
}

export function csrfCookieName(slug: string): string {
  return slug ? `ar_csrf_${slug}` : "ar_csrf";
}

export function sessionCookieName(slug: string): string {
  return slug ? `ar_session_${slug}` : "ar_session";
}

/** The workspace's CSRF token from the page's cookies, or "". */
export function csrfToken(slug: string = currentSlug()): string {
  if (typeof document === "undefined") return "";
  const name = csrfCookieName(slug);
  for (const part of document.cookie.split("; ")) {
    if (part.startsWith(`${name}=`)) return decodeURIComponent(part.slice(name.length + 1));
  }
  return "";
}

/**
 * Where sign-in sends a person afterwards. Only a local path is allowed, never an
 * absolute URL, to avoid an open redirect. A path under another workspace is not this
 * sign-in's to open either.
 */
export function safeReturnTo(value: string | null, slug: string): string {
  if (value?.startsWith("/") && !value.startsWith("//")) {
    const other = slugOfPath(value);
    if (!other || other === slug) return tenantPath(slug, value);
  }
  return tenantPath(slug, "/");
}

/** Where to go once a workspace is named: the page first asked for, or its sign-in. */
export function workspaceEntry(slug: string, next: string | null): string {
  if (next && isWorkspacePath(next)) return tenantPath(slug, stripTenant(next));
  return tenantPath(slug, "/login");
}
