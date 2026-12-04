"use client";

import { Plug } from "lucide-react";
import { useParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { type FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { AppShell } from "@/components/app-shell";
import { ActionStatus } from "@/components/common/detail-state";
import { ListPagination, usePagedRows } from "@/components/common/list-pagination";
import { EmptyState } from "@/components/common/management-layout";
import { PageHeader } from "@/components/page-header";
import { TenantLink } from "@/components/tenant-link";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";

type Row = Record<string, unknown>;

function proofOf(row: Row): "unit" | "contract" | "live" {
  const explicit = String(row.proof ?? "");
  if (explicit === "unit" || explicit === "contract" || explicit === "live") return explicit;
  const verification = String(row.verification ?? "not_live");
  if (verification === "live") return "live";
  if (verification === "public") return "contract";
  return "unit";
}

function proofLabel(
  t: (key: "proofUnit" | "proofContract" | "proofLive") => string,
  proof: string,
) {
  if (proof === "live") return t("proofLive");
  if (proof === "contract") return t("proofContract");
  return t("proofUnit");
}

export function ConnectorsScreen({ slug }: { slug?: string }) {
  const t = useTranslations("connectors");
  const connections = useTranslations("connections");
  const params = useParams<{ slug?: string }>();
  const selected = slug ?? params.slug;
  const [rows, setRows] = useState<Row[]>([]);
  const [detail, setDetail] = useState<Row | null>(null);
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [name, setName] = useState("");
  const [username, setUsername] = useState("");
  const [secret, setSecret] = useState("");
  const [clientId, setClientId] = useState("");
  const [kind, setKind] = useState("");
  const [config, setConfig] = useState<Record<string, string>>({});

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const page = await api<{ items: Row[] }>("/api/v1/connectors");
      setRows(page.items ?? []);
      if (selected) {
        setDetail(await api<Row>(`/api/v1/connectors/${selected}`));
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : t("error"));
    } finally {
      setLoading(false);
    }
  }, [selected, t]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (!detail) return;
    setKind(String(detail.authKind ?? ""));
    setName(String(detail.slug ?? ""));
  }, [detail]);

  const categories = useMemo(
    () => [...new Set(rows.map((row) => String(row.category ?? "")))].filter(Boolean),
    [rows],
  );
  const visible = rows.filter((row) => {
    const text = `${row.name} ${row.summary} ${row.category}`.toLowerCase();
    if (query.trim() && !text.includes(query.trim().toLowerCase())) return false;
    if (category && row.category !== category) return false;
    return true;
  });

  const pagination = usePagedRows(visible, `${query}::${category}`);
  const groups = new Map<string, Row[]>();
  for (const row of pagination.rows) {
    const group = String(row.category || t("uncategorized"));
    groups.set(group, [...(groups.get(group) ?? []), row]);
  }
  const authLabel = (value: string) => {
    switch (value) {
      case "api_key":
        return connections("authKinds.api_key");
      case "bearer":
        return connections("authKinds.bearer");
      case "basic":
        return connections("authKinds.basic");
      case "oauth_authorization_code":
        return connections("authKinds.oauth_authorization_code");
      case "oauth_client_credentials":
        return connections("authKinds.oauth_client_credentials");
      default:
        return value;
    }
  };

  async function install(event: FormEvent) {
    event.preventDefault();
    if (!selected || busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await api(`/api/v1/connectors/${selected}:install`, {
        method: "POST",
        body: JSON.stringify({
          connectionName: name,
          kind,
          secret,
          username,
          clientId,
          config,
        }),
      });
      setSecret("");
      setNotice(t("saved"));
      await load();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : t("error"));
    } finally {
      setBusy(false);
    }
  }

  async function signInProvider(connectionId: string) {
    if (!connectionId) return;
    setBusy(true);
    setError("");
    try {
      const started = await api<{ authorizeUrl?: string; authorize_url?: string }>(
        `/api/v1/service-connections/${connectionId}:authorize`,
        { method: "POST", body: "{}" },
      );
      const url = started.authorizeUrl || started.authorize_url;
      if (url) window.location.assign(url);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : t("error"));
    } finally {
      setBusy(false);
    }
  }

  async function testConnection() {
    const installId = String((detail?.install as Row | undefined)?.id ?? "");
    if (!installId) return;
    setBusy(true);
    setError("");
    try {
      const result = await api<Row>(`/api/v1/connector-installs/${installId}:test`, {
        method: "POST",
      });
      setNotice(result.ok ? t("tested") : String(result.error ?? t("error")));
      await load();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : t("error"));
    } finally {
      setBusy(false);
    }
  }

  async function toggleTool(toolName: string, enabled: boolean) {
    const installRow = detail?.install as Row | undefined;
    const installId = String(installRow?.id ?? "");
    if (!installId) return;
    const current = Array.isArray(installRow?.disabledTools)
      ? (installRow.disabledTools as string[])
      : [];
    const disabled = enabled ? current.filter((item) => item !== toolName) : [...current, toolName];
    setBusy(true);
    try {
      await api(`/api/v1/connector-installs/${installId}`, {
        method: "PATCH",
        body: JSON.stringify({ disabledTools: disabled }),
      });
      await load();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : t("error"));
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    const installId = String((detail?.install as Row | undefined)?.id ?? "");
    if (!installId) return;
    setBusy(true);
    try {
      await api(`/api/v1/connector-installs/${installId}`, { method: "DELETE" });
      setNotice(t("removed"));
      await load();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : t("error"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AppShell>
      <ActionStatus busy={busy} />
      <PageHeader
        title={selected ? String(detail?.name ?? t("title")) : t("title")}
        body={selected ? String(detail?.summary ?? "") : t("body")}
        actions={
          selected ? (
            <Button asChild variant="outline">
              <TenantLink href="/connectors">{t("back")}</TenantLink>
            </Button>
          ) : null
        }
      />
      {error ? (
        <p role="alert">
          {error}{" "}
          <button className="underline" onClick={() => void load()} type="button">
            {t("retry")}
          </button>
        </p>
      ) : null}
      {notice ? <p role="status">{notice}</p> : null}
      {loading ? <Skeleton className="h-40 w-full" /> : null}
      {!loading && !selected ? (
        <>
          <div className="mb-4 flex flex-col gap-3 sm:flex-row">
            <label className="min-w-0 flex-1 text-sm" htmlFor="connector-search">
              {t("search")}
              <Input
                className="mt-1"
                id="connector-search"
                type="search"
                onChange={(event) => setQuery(event.target.value)}
                value={query}
              />
            </label>
            <label className="text-sm" htmlFor="connector-category">
              {t("category")}
              <select
                className="mt-1 block h-10 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3"
                id="connector-category"
                onChange={(event) => setCategory(event.target.value)}
                value={category}
              >
                <option value="">{t("all")}</option>
                {categories.map((item) => (
                  <option key={item} value={item}>
                    {item}
                  </option>
                ))}
              </select>
            </label>
          </div>
          {!error && visible.length === 0 ? <EmptyState title={t("empty")} /> : null}
          <details className="mb-5 text-sm text-[var(--muted-foreground)]">
            <summary className="cursor-pointer font-medium text-[var(--foreground)]">
              {t("proofDetails")}
            </summary>
            <p className="mt-2 max-w-3xl">{t("proofHint")}</p>
          </details>
          <div className="space-y-7">
            {[...groups].map(([group, items]) => (
              <section key={group} aria-label={group}>
                <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold">
                  <Plug size={16} aria-hidden="true" />
                  {group}
                </h2>
                <ul className="grid gap-3 md:grid-cols-2">
                  {items.map((row) => {
                    const rowSlug = String(row.slug);
                    const proof = proofOf(row);
                    return (
                      <li key={rowSlug}>
                        <TenantLink
                          className="flex h-full flex-col rounded-xl border border-[var(--border)] bg-[var(--card)] p-4 hover:bg-[var(--muted)]"
                          href={`/connectors/${rowSlug}`}
                        >
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-medium">{String(row.name)}</span>
                            <Badge>{proofLabel(t, proof)}</Badge>
                            {proof !== "live" ? <Badge>{t("notOffered")}</Badge> : null}
                            {row.installed ? <Badge>{t("installed")}</Badge> : null}
                          </div>
                          <p className="mt-2 text-sm text-[var(--muted-foreground)]">
                            {String(row.summary)}
                          </p>
                          <p className="mt-auto pt-3 text-sm underline">{t("open")}</p>
                        </TenantLink>
                      </li>
                    );
                  })}
                </ul>
              </section>
            ))}
          </div>
          {rows.length > 0 ? <ListPagination {...pagination} /> : null}
        </>
      ) : null}
      {!loading && selected && detail ? (
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
          <section>
            <div className="flex flex-wrap gap-2">
              <Badge>{proofLabel(t, proofOf(detail))}</Badge>
              {proofOf(detail) !== "live" ? <Badge>{t("notOffered")}</Badge> : null}
              <Badge>{detail.installed ? t("installed") : t("notInstalled")}</Badge>
            </div>
            <p className="mt-3 text-sm text-[var(--muted-foreground)]">{t("proofHint")}</p>
            <p className="mt-3 text-sm">{String(detail.verificationNote ?? "")}</p>
            <p className="mt-2 text-sm text-[var(--muted-foreground)]">
              {t("rate", { count: Number(detail.ratePerMinute ?? 0) })}
            </p>
            <h2 className="mt-6 text-lg font-medium">{t("guide")}</h2>
            <ol className="mt-2 list-decimal space-y-2 pl-5 text-sm">
              {(Array.isArray(detail.steps) ? (detail.steps as string[]) : []).map((step) => (
                <li key={step}>{step}</li>
              ))}
            </ol>
            <p className="mt-4">
              <a
                className="underline"
                href={String(detail.registrationUrl ?? "")}
                rel="noreferrer"
                target="_blank"
              >
                {t("register")}
              </a>
            </p>
            <p className="mt-2 text-sm">
              {t("docs")}: <code>{String(detail.docs ?? "")}</code>
            </p>
            <h2 className="mt-6 text-lg font-medium">{t("scopes")}</h2>
            {Array.isArray(detail.scopes) && detail.scopes.length > 0 ? (
              <ul className="mt-2 list-disc pl-5 text-sm">
                {(detail.scopes as string[]).map((scope) => (
                  <li key={scope}>
                    <code>{scope}</code>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-2 text-sm text-[var(--muted-foreground)]">{t("noScopes")}</p>
            )}
            <h2 className="mt-6 text-lg font-medium">{t("tools")}</h2>
            <ul className="mt-2 grid gap-2">
              {(Array.isArray(detail.tools) ? (detail.tools as Row[]) : []).map((tool) => {
                const toolName = String(tool.name);
                const enabled = Boolean(tool.enabled);
                return (
                  <li
                    className="flex items-start justify-between gap-3 rounded-lg border border-[var(--border)] p-3"
                    key={toolName}
                  >
                    <div>
                      <p className="text-sm font-medium">
                        {String(tool.title)}{" "}
                        <span className="text-[var(--muted-foreground)]">
                          {proofLabel(t, proofOf(tool.proof ? tool : detail))}
                          {" · "}
                          {tool.risk === "W2" ? t("asks") : t("read")}
                        </span>
                      </p>
                      <p className="text-sm text-[var(--muted-foreground)]">
                        {String(tool.description)}
                      </p>
                    </div>
                    {detail.installed && proofOf(detail) === "live" ? (
                      <label className="flex items-center gap-2 text-sm">
                        <input
                          checked={enabled}
                          onChange={(event) => void toggleTool(toolName, event.target.checked)}
                          type="checkbox"
                        />
                        {t("enable")}
                      </label>
                    ) : null}
                  </li>
                );
              })}
            </ul>
            {proofOf(detail) === "live" ? (
              <p className="mt-4 text-sm">
                <TenantLink className="underline" href="/agents">
                  {t("attach")}
                </TenantLink>
              </p>
            ) : (
              <p className="mt-4 text-sm">{t("notOffered")}</p>
            )}
          </section>
          <section className="rounded-xl border border-[var(--border)] bg-[var(--card)] p-4">
            {detail.installed ? (
              <div className="grid gap-3">
                <p className="text-sm">
                  {t("connectionName")}:{" "}
                  {String((detail.install as Row | undefined)?.connectionName ?? "")}
                </p>
                {(detail.install as Row | undefined)?.lastError ? (
                  <p role="alert">{String((detail.install as Row).lastError)}</p>
                ) : null}
                <Button onClick={() => void testConnection()} type="button">
                  {t("test")}
                </Button>
                {detail.authorizeUrl ? (
                  <a className="text-sm underline" href={String(detail.authorizeUrl)}>
                    {t("reconnect")}
                  </a>
                ) : null}
                {(detail.install as Row | undefined)?.connectionId ? (
                  <Button
                    onClick={() =>
                      void signInProvider(
                        String((detail.install as Row | undefined)?.connectionId ?? ""),
                      )
                    }
                    type="button"
                    variant="outline"
                  >
                    {t("signInProvider")}
                  </Button>
                ) : null}
                <Button onClick={() => void remove()} type="button" variant="outline">
                  {t("remove")}
                </Button>
              </div>
            ) : (
              <form className="grid gap-3" onSubmit={(event) => void install(event)}>
                <label className="text-sm" htmlFor="connector-name">
                  {t("connectionName")}
                  <Input
                    className="mt-1"
                    id="connector-name"
                    onChange={(event) => setName(event.target.value)}
                    value={name}
                  />
                </label>
                <label className="text-sm" htmlFor="connector-kind">
                  {t("kind")}
                  <select
                    className="mt-1 block h-10 w-full rounded-lg border border-[var(--border)] bg-[var(--card)] px-3"
                    id="connector-kind"
                    onChange={(event) => setKind(event.target.value)}
                    value={kind}
                  >
                    {(Array.isArray(detail.authKinds) ? (detail.authKinds as string[]) : []).map(
                      (item) => (
                        <option key={item} value={item}>
                          {authLabel(item)}
                        </option>
                      ),
                    )}
                  </select>
                </label>
                {kind === "basic" ? (
                  <label className="text-sm" htmlFor="connector-username">
                    {t("username")}
                    <Input
                      className="mt-1"
                      id="connector-username"
                      onChange={(event) => setUsername(event.target.value)}
                      value={username}
                    />
                  </label>
                ) : null}
                {kind.startsWith("oauth") ? (
                  <label className="text-sm" htmlFor="connector-client">
                    {t("clientId")}
                    <Input
                      className="mt-1"
                      id="connector-client"
                      onChange={(event) => setClientId(event.target.value)}
                      value={clientId}
                    />
                  </label>
                ) : null}
                <label className="text-sm" htmlFor="connector-secret">
                  {kind === "basic"
                    ? connections("servicePassword")
                    : kind.startsWith("oauth")
                      ? connections("serviceClientSecret")
                      : kind === "api_key"
                        ? connections("serviceApiKey")
                        : kind === "bearer"
                          ? connections("serviceBearer")
                          : t("secret")}
                  <Input
                    className="mt-1"
                    id="connector-secret"
                    onChange={(event) => setSecret(event.target.value)}
                    type="password"
                    value={secret}
                  />
                </label>
                {(Array.isArray(detail.fields) ? (detail.fields as Row[]) : []).map((field) => {
                  const fieldName = String(field.name);
                  return (
                    <label className="text-sm" htmlFor={`field-${fieldName}`} key={fieldName}>
                      {String(field.label)}
                      <Input
                        className="mt-1"
                        id={`field-${fieldName}`}
                        onChange={(event) =>
                          setConfig((current) => ({ ...current, [fieldName]: event.target.value }))
                        }
                        placeholder={String(field.placeholder ?? "")}
                        value={config[fieldName] ?? ""}
                      />
                    </label>
                  );
                })}
                <Button type="submit">
                  {proofOf(detail) === "live" ? t("connect") : t("saveCredentials")}
                </Button>
              </form>
            )}
          </section>
        </div>
      ) : null}
    </AppShell>
  );
}
