"use client";

import { usePathname, useRouter } from "next/navigation";
import { useMemo, useRef, useSyncExternalStore } from "react";

import { currentSlug, stripTenant, tenantPath } from "@/lib/tenant";

// The parts of the router the screens use.
type Router = Pick<
  ReturnType<typeof useRouter>,
  "back" | "forward" | "refresh" | "push" | "replace" | "prefetch"
>;

const never = () => () => undefined;
const none = () => "";

/**
 * The workspace of the page in the browser.
 *
 * It is "" on the server and while the page hydrates, then the real one: a page built
 * ahead of time has no workspace in it, and reading the address at once would not match.
 */
export function useTenantSlug(): string {
  return useSyncExternalStore(never, currentSlug, none);
}

function inside(href: string): string {
  return tenantPath(currentSlug(), href);
}

/**
 * `useRouter()` whose `push`, `replace` and `prefetch` stay inside the current workspace.
 *
 * The returned object and its functions never change, so an effect that depends on one
 * of them does not run again on every render.
 */
export function useTenantRouter(): Router {
  const router = useRouter();
  const latest = useRef(router);
  latest.current = router;
  return useMemo<Router>(
    () => ({
      back: () => latest.current.back(),
      forward: () => latest.current.forward(),
      refresh: () => latest.current.refresh(),
      // Options are passed on only when given, as a caller of the plain router would.
      push: (href, options) =>
        options ? latest.current.push(inside(href), options) : latest.current.push(inside(href)),
      replace: (href, options) =>
        options
          ? latest.current.replace(inside(href), options)
          : latest.current.replace(inside(href)),
      prefetch: (href, options) =>
        options
          ? latest.current.prefetch(inside(href), options)
          : latest.current.prefetch(inside(href)),
    }),
    [],
  );
}

/** The page path without the workspace, for comparing against in-app paths. */
export function useTenantPathname(): string {
  return stripTenant(usePathname() ?? "/");
}
