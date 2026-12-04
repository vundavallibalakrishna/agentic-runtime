"use client";

import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState } from "react";
import { AppShell } from "@/components/app-shell";
import { ActionStatus } from "@/components/common/detail-state";
import { ListPagination, usePagedRows } from "@/components/common/list-pagination";
import { EmptyState, ManagementLayout } from "@/components/common/management-layout";
import { PageHeader } from "@/components/page-header";
import { TenantAnchor } from "@/components/tenant-link";
import { Badge, statusTone } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, api } from "@/lib/api";

import { M22Panels } from "./m22-panels";

type Row = Record<string, unknown>;

function proofLabel(
  t: (key: "proofUnit" | "proofContract" | "proofLive") => string,
  proof: string,
) {
  if (proof === "live") return t("proofLive");
  if (proof === "contract") return t("proofContract");
  return t("proofUnit");
}

export function ToolsScreen() {
  const t = useTranslations("tools");
  const [serverQuery, setServerQuery] = useState("");
  const [callQuery, setCallQuery] = useState("");
  const [servers, setServers] = useState<Row[]>([]);
  const [tools, setTools] = useState<Row[]>([]);
  const [calls, setCalls] = useState<Row[]>([]);
  const [egress, setEgress] = useState("");
  const [searchProvider, setSearchProvider] = useState("none");
  const [searchSecret, setSearchSecret] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [slug, setSlug] = useState("");
  const [name, setName] = useState("");
  const [address, setAddress] = useState("");
  const [transport, setTransport] = useState("streamable");
  const [connectionName, setConnectionName] = useState("");
  const [notice, setNotice] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const rows = (page: { items?: Row[]; data?: Row[] }) => page.items ?? page.data ?? [];
      const [serverPage, callPage] = await Promise.all([
        api<{ items?: Row[]; data?: Row[] }>("/api/v1/tool-servers"),
        api<{ items?: Row[]; data?: Row[] }>("/api/v1/tool-calls"),
      ]);
      const toolPage = await api<{ items?: Row[]; data?: Row[] }>("/api/v1/tools").catch(() => ({
        items: [],
      }));
      const tenant = await api<{
        settings?: {
          egressAllowlist?: string[];
          search?: { provider?: string; secretName?: string };
        };
      }>("/api/v1/tenant").catch(() => ({ settings: undefined }));
      setServers(rows(serverPage));
      setTools(rows(toolPage));
      setCalls(rows(callPage));
      setEgress((tenant.settings?.egressAllowlist ?? []).join("\n"));
      setSearchProvider(tenant.settings?.search?.provider ?? "none");
      setSearchSecret(tenant.settings?.search?.secretName ?? "");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : t("error"));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void load();
  }, [load]);

  async function saveAccess() {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await api("/api/v1/tenant", {
        method: "PATCH",
        body: JSON.stringify({
          settings: {
            egressAllowlist: egress
              .split("\n")
              .map((item) => item.trim())
              .filter(Boolean),
            search: { provider: searchProvider, secretName: searchSecret.trim() },
          },
        }),
      });
      setNotice(t("accessSaved"));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : t("error"));
    } finally {
      setBusy(false);
    }
  }

  async function register() {
    if (busy) return;
    setBusy(true);
    setNotice("");
    setError("");
    try {
      // This form registers a remote MCP server. A database is connected as a data
      // connection, and an OpenAPI document is imported; neither is a kind chosen here.
      const config: Record<string, unknown> = {};
      let endpoint = address;
      if (connectionName.trim()) {
        config.connection = connectionName.trim();
      }
      if (transport !== "streamable") {
        config.transport = transport;
      }
      if (transport === "stdio") {
        endpoint = "stdio://sandbox";
        config.command = address.split(/\s+/).filter(Boolean);
      }
      const created = await api<Row>("/api/v1/tool-servers", {
        method: "POST",
        body: JSON.stringify({
          slug,
          name,
          kind: "remote_mcp",
          version: {
            version: "1.0.0",
            endpointUrl: endpoint,
            authMode: "none",
            config,
          },
        }),
      });
      const serverId = String(created.id);
      const versions = created.versions as Row[] | undefined;
      const versionId = String(versions?.[0]?.id ?? "");
      const detail = await api<Row>(`/api/v1/tool-servers/${serverId}/versions/${versionId}`);
      const tools = (detail.tools as Row[] | undefined) ?? [];
      for (const tool of tools) {
        await api(
          `/api/v1/tool-servers/${serverId}/versions/${versionId}/tools/${String(tool.id)}`,
          {
            method: "PATCH",
            body: JSON.stringify({ riskClass: String(tool.riskClass ?? "R0") }),
          },
        );
      }
      await api(`/api/v1/tool-servers/${serverId}/versions/${versionId}:submit`, {
        method: "POST",
      });
      try {
        await api(`/api/v1/tool-servers/${serverId}/versions/${versionId}:approve`, {
          method: "POST",
          body: JSON.stringify({ notes: "Confirmed from the simple wizard." }),
        });
        setNotice(t("approved"));
      } catch (failure) {
        if (!(failure instanceof ApiError) || failure.status !== 403) throw failure;
        setNotice(t("submitted"));
      }
      await load();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : t("error"));
    } finally {
      setBusy(false);
    }
  }

  const matchingServers = useMemo(
    () =>
      servers.filter((row) =>
        [row.name, row.slug, row.kind, row.status]
          .join(" ")
          .toLocaleLowerCase()
          .includes(serverQuery.trim().toLocaleLowerCase()),
      ),
    [servers, serverQuery],
  );
  const matchingCalls = useMemo(
    () =>
      calls.filter((row) =>
        [row.qualifiedName, row.status]
          .join(" ")
          .toLocaleLowerCase()
          .includes(callQuery.trim().toLocaleLowerCase()),
      ),
    [calls, callQuery],
  );
  const serverPage = usePagedRows(matchingServers, serverQuery);
  const callPage = usePagedRows(matchingCalls, callQuery);

  return (
    <AppShell>
      <ActionStatus busy={busy} />
      <fieldset disabled={busy} className="min-w-0">
        <PageHeader title={t("title")} body={t("body")} />
        <div className="mb-6 flex flex-wrap gap-2">
          <Button asChild variant="outline">
            <TenantAnchor href="/connections">{t("connections")}</TenantAnchor>
          </Button>
          <Button asChild variant="ghost">
            <TenantAnchor href="/chat?agent=desk">{t("desk")}</TenantAnchor>
          </Button>
        </div>
        <ManagementLayout
          title={t("listTitle")}
          formTitle={t("register")}
          form={
            <form
              className="grid gap-4"
              onSubmit={(event) => {
                event.preventDefault();
                void register();
              }}
            >
              <label className="block text-sm" htmlFor="tool-slug">
                {t("slug")}
                <Input
                  id="tool-slug"
                  onChange={(event) => setSlug(event.target.value)}
                  value={slug}
                />
              </label>
              <label className="block text-sm" htmlFor="tool-name">
                {t("name")}
                <Input
                  id="tool-name"
                  onChange={(event) => setName(event.target.value)}
                  value={name}
                />
              </label>
              <label className="block text-sm" htmlFor="tool-address">
                {t("address")}
                <Input
                  id="tool-address"
                  onChange={(event) => setAddress(event.target.value)}
                  value={address}
                />
              </label>
              <label className="block text-sm" htmlFor="tool-transport">
                {t("transport")}
                <select
                  className="mt-1 w-full rounded-md border border-[var(--border)] bg-transparent px-2 py-2"
                  id="tool-transport"
                  onChange={(event) => setTransport(event.target.value)}
                  value={transport}
                >
                  <option value="streamable">{t("transportHttp")}</option>
                  <option value="sse">{t("transportSse")}</option>
                  <option value="stdio">{t("transportStdio")}</option>
                </select>
              </label>
              <label className="block text-sm" htmlFor="tool-connection">
                {t("importConnection")}
                <Input
                  id="tool-connection"
                  onChange={(event) => setConnectionName(event.target.value)}
                  value={connectionName}
                />
              </label>
              <Button disabled={!slug.trim() || !name.trim() || !address.trim()} type="submit">
                {t("save")}
              </Button>
              {notice ? <p role="status">{notice}</p> : null}
            </form>
          }
        >
          {loading ? (
            <div aria-busy="true" className="space-y-2">
              <Skeleton className="h-8 w-48" />
              <Skeleton className="h-24 w-full" />
              <p className="sr-only">{t("loading")}</p>
            </div>
          ) : null}
          {error ? (
            <div className="mb-4" role="alert">
              <p>{error}</p>
              <Button onClick={() => void load()} type="button" variant="outline">
                {t("retry")}
              </Button>
            </div>
          ) : null}
          {!loading && !error && servers.length === 0 ? <EmptyState title={t("empty")} /> : null}
          {!loading && servers.length > 0 ? (
            <label className="mb-4 block text-sm" htmlFor="server-search">
              {t("findServer")}
              <Input
                className="mt-2"
                id="server-search"
                type="search"
                value={serverQuery}
                onChange={(event) => setServerQuery(event.target.value)}
              />
            </label>
          ) : null}
          {!loading && servers.length > 0 && !matchingServers.length ? (
            <p role="status" className="mb-4 text-sm text-[var(--muted-foreground)]">
              {t("noMatches")}
            </p>
          ) : null}
          {!loading && servers.length > 0 ? (
            <ul className="row-list mb-8">
              {serverPage.rows.map((server) => (
                <li className="px-4 py-3" key={String(server.id)}>
                  <h2 className="text-base font-semibold">{String(server.name)}</h2>
                  <p className="mt-1 flex flex-wrap items-center gap-2 text-sm text-[var(--muted-foreground)]">
                    {String(server.slug)} · {String(server.kind)}
                    <Badge tone={statusTone(String(server.status))}>{String(server.status)}</Badge>
                  </p>
                </li>
              ))}
            </ul>
          ) : null}
          {!loading && !error && servers.length > 0 ? (
            <div className="mb-8">
              <ListPagination {...serverPage} label={t("listTitle")} />
            </div>
          ) : null}
          <section className="mb-8 rounded-xl border border-[var(--border)] bg-[var(--card)] px-4 py-3">
            <h2 className="text-lg font-medium">{t("generalTitle")}</h2>
            <p className="mt-1 text-sm text-[var(--muted-foreground)]">{t("generalBody")}</p>
            <ul className="mt-3 space-y-2">
              {tools
                .filter((tool) => String(tool.qualifiedName ?? "").startsWith("general."))
                .map((tool) => (
                  <li key={String(tool.id ?? tool.qualifiedName)}>
                    <p className="flex flex-wrap items-center gap-2 font-medium">
                      {String(tool.qualifiedName ?? "")}
                      <Badge>{proofLabel(t, String(tool.proof ?? "unit"))}</Badge>
                    </p>
                    <p className="text-sm text-[var(--muted-foreground)]">
                      {String(tool.riskClass ?? "")} · {String(tool.description ?? "")}
                    </p>
                  </li>
                ))}
            </ul>
            <form
              className="mt-4 grid gap-3"
              onSubmit={(event) => {
                event.preventDefault();
                void saveAccess();
              }}
            >
              <label className="block text-sm" htmlFor="egress-hosts">
                {t("egress")}
                <textarea
                  className="mt-1 min-h-16 w-full rounded-lg border border-[var(--border)] bg-[var(--background)] p-3 text-sm"
                  id="egress-hosts"
                  onChange={(event) => setEgress(event.target.value)}
                  value={egress}
                />
              </label>
              <label className="block text-sm" htmlFor="search-provider">
                {t("searchProvider")}
                <select
                  className="mt-1 w-full rounded-md border border-[var(--border)] bg-transparent px-2 py-2"
                  id="search-provider"
                  onChange={(event) => setSearchProvider(event.target.value)}
                  value={searchProvider}
                >
                  <option value="none">{t("searchNone")}</option>
                  <option value="brave">Brave</option>
                  <option value="tavily">Tavily</option>
                </select>
              </label>
              <label className="block text-sm" htmlFor="search-secret">
                {t("searchSecret")}
                <Input
                  id="search-secret"
                  onChange={(event) => setSearchSecret(event.target.value)}
                  value={searchSecret}
                />
              </label>
              <p className="text-sm text-[var(--muted-foreground)]">{t("searchHelp")}</p>
              <Button type="submit">{t("saveAccess")}</Button>
            </form>
          </section>

          <M22Panels onChanged={load} tools={tools} />
          <section>
            <h2 className="mb-2 text-lg font-medium">{t("calls")}</h2>
            {calls.length > 0 ? (
              <label className="mb-4 block text-sm" htmlFor="call-search">
                {t("findCall")}
                <Input
                  className="mt-2"
                  id="call-search"
                  type="search"
                  value={callQuery}
                  onChange={(event) => setCallQuery(event.target.value)}
                />
              </label>
            ) : null}
            {calls.length > 0 && !matchingCalls.length ? (
              <p role="status" className="mb-4 text-sm text-[var(--muted-foreground)]">
                {t("noMatches")}
              </p>
            ) : null}
            {calls.length === 0 ? (
              <p className="text-sm text-[var(--muted-foreground)]">{t("noCalls")}</p>
            ) : null}
            <ul className="row-list">
              {callPage.rows.map((call) => (
                <li className="px-3 py-2 text-sm" key={String(call.id)}>
                  <p>{String(call.qualifiedName ?? "")}</p>
                  <p className="text-[var(--muted-foreground)]">{String(call.status ?? "")}</p>
                  <p>{String(call.resultPreview ?? "")}</p>
                </li>
              ))}
            </ul>
            {calls.length > 0 ? <ListPagination {...callPage} label={t("calls")} /> : null}
          </section>
        </ManagementLayout>
      </fieldset>
    </AppShell>
  );
}
