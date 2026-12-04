"use client";

import Link from "next/link";
import type { ComponentProps } from "react";

import { tenantPath } from "@/lib/tenant";
import { useTenantSlug } from "@/lib/use-tenant-router";

type LinkProps = Omit<ComponentProps<typeof Link>, "href"> & { href: string };

/** A `next/link` that stays inside the current workspace. */
export function TenantLink({ href, ...rest }: LinkProps) {
  const slug = useTenantSlug();
  return <Link href={tenantPath(slug, href)} {...rest} />;
}

/** A plain link (a full page load) that stays inside the current workspace. */
export function TenantAnchor({ href, children, ...rest }: ComponentProps<"a"> & { href: string }) {
  const slug = useTenantSlug();
  return (
    <a href={tenantPath(slug, href)} {...rest}>
      {children}
    </a>
  );
}
