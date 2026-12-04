import { TenantLink } from "@/components/tenant-link";

export default function NotFound() {
  return (
    <main className="p-6">
      <h1 className="text-xl font-semibold">Page not found</h1>
      <TenantLink href="/">Back home</TenantLink>
    </main>
  );
}
