import { headers } from "next/headers";
import { redirect } from "next/navigation";

import { isSlug, TENANT_HEADER, tenantPath } from "@/lib/tenant";

export default async function HomePage() {
  // The proxy names the workspace of the address on the request it passes on.
  const slug = (await headers()).get(TENANT_HEADER) ?? "";
  redirect(tenantPath(isSlug(slug) ? slug : "", "/chat"));
}
