"use client";

import { Plug } from "lucide-react";
import { useParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";
import { MemoryReview } from "@/components/agent-builder/MemoryReview";
import { ActionStatus, BackButton, DetailState } from "@/components/common/detail-state";
import { PageHeader } from "@/components/page-header";
import { TenantLink } from "@/components/tenant-link";
import { Badge, statusTone } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { definitionToYaml, type JsonValue, yamlToDefinition } from "@/lib/agent-yaml";
import { api } from "@/lib/api";
import { chatAliases } from "@/lib/model-aliases";

import { ExposePanel } from "./expose-panel";
import { mergeSetup } from "./merge-setup";
import { SetupSuggestions } from "./setup-suggestions";
import type { AgentDetail, Definition, SetupSelection, ValidationReport } from "./types";

const ADVANCED = [
  "instructions",
  "model",
  "tools",
  "knowledge",
  "skills",
  "subagents",
  "yaml",
] as const;

export function AgentEditor() {
  const t = useTranslations("agents");
  const detail = useTranslations("detail");
  const suggestions = useTranslations("setupSuggestions");
  const locale = useLocale();
  const [notice, setNotice] = useState("");
  const params = useParams<{ id: string }>();
  const agentId = params.id;
  const [agent, setAgent] = useState<AgentDetail | null>(null);
  const [definition, setDefinition] = useState<Definition>({});
  const [yaml, setYaml] = useState("");
  const [yamlError, setYamlError] = useState("");
  const [advanced, setAdvanced] = useState(false);
  const [note, setNote] = useState("");
  const [report, setReport] = useState<ValidationReport | null>(null);
  const [versions, setVersions] = useState<{ version: number; state: string }[]>([]);
  const [chatText, setChatText] = useState("");
  const [chatReply, setChatReply] = useState("");
  const [bundle, setBundle] = useState("");
  const [importText, setImportText] = useState("");
  const [importResult, setImportResult] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [name, setName] = useState("");
  const [visibility, setVisibility] = useState("private");
  const [servers, setServers] = useState<{ slug: string; name: string; kind?: string }[]>([]);
  const [catalogue, setCatalogue] = useState<
    { name: string; server: string; source: string; risk: string }[]
  >([]);
  const [aliases, setAliases] = useState<string[]>([]);
  const [peers, setPeers] = useState<{ id: string; slug: string; name: string }[]>([]);

  const load = useCallback(async () => {
    setAgent(null);
    setLoading(true);
    setError("");
    try {
      const body = await api<AgentDetail>(`/api/v1/agents/${agentId}`);
      // A template is never run, so another agent cannot call it.
      void api<{ items?: { id: string; slug: string; name: string; isTemplate?: boolean }[] }>(
        "/api/v1/agents?template=false",
      )
        .then((agentPage) =>
          setPeers(
            (agentPage.items ?? []).filter(
              (item) => item.id !== agentId && item.slug && item.isTemplate !== true,
            ),
          ),
        )
        .catch(() => setPeers([]));
      const source = body.draft?.definition ?? body.published?.definition ?? {};
      const history = await api<{ items: { version: number; state: string }[] }>(
        `/api/v1/agents/${agentId}/versions`,
      );
      setAgent(body);
      setName(body.name ?? "");
      setVisibility(body.visibility ?? "private");
      setDefinition(source);
      setYaml(definitionToYaml(source as JsonValue));
      setVersions(history.items ?? []);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : t("error"));
    } finally {
      setLoading(false);
    }
  }, [agentId, t]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    void api<{ items?: { slug?: string; name?: string; kind?: string }[] }>("/api/v1/tool-servers")
      .then((page) =>
        setServers(
          (page.items ?? [])
            .map((row) => ({
              slug: String(row.slug ?? ""),
              name: String(row.name ?? row.slug ?? ""),
              kind: String(row.kind ?? ""),
            }))
            .filter((row) => row.slug),
        ),
      )
      .catch(() => setServers([]));
    void api<{
      items?: {
        qualifiedName?: string;
        riskClass?: string;
        source?: string;
        server?: { slug?: string };
      }[];
    }>("/api/v1/tools")
      .then((page) =>
        setCatalogue(
          (page.items ?? [])
            .map((row) => ({
              name:
                String(row.qualifiedName ?? "")
                  .split(".")
                  .slice(1)
                  .join(".") || String(row.qualifiedName ?? ""),
              server: String(row.server?.slug ?? ""),
              source: String(row.source ?? ""),
              risk: String(row.riskClass ?? ""),
            }))
            .filter((row) => row.server && row.name),
        ),
      )
      .catch(() => setCatalogue([]));
    void chatAliases().then(setAliases);
  }, []);

  function budgetValue(key: keyof NonNullable<Definition["budget"]>, fallback: number) {
    return definition.budget?.[key] ?? fallback;
  }

  function toggleCallee(slug: string) {
    const allowed = new Set(definition.subagents?.allowed ?? []);
    if (allowed.has(slug)) allowed.delete(slug);
    else allowed.add(slug);
    updateDefinition({
      ...definition,
      subagents: { ...definition.subagents, allowed: [...allowed] },
    });
  }

  function setBudget(key: keyof NonNullable<Definition["budget"]>, value: number) {
    updateDefinition({
      ...definition,
      budget: { ...definition.budget, [key]: value },
    });
  }

  function attachServers(slugs: string[], on: boolean) {
    const current = definition.tools ?? [];
    const rest = current.filter((tool) => !slugs.includes(tool.server ?? ""));
    updateDefinition({
      ...definition,
      tools: on
        ? [...rest, ...slugs.map((slug) => ({ server: slug, version: "*", include: ["*"] }))]
        : rest,
    });
  }

  function toggleTool(server: string, name: string) {
    const current = definition.tools ?? [];
    const binding = current.find((tool) => tool.server === server);
    const selected = new Set((binding?.include ?? []).filter((item) => item !== "*"));
    if (binding?.include?.includes("*")) {
      for (const tool of catalogue.filter((item) => item.server === server))
        selected.add(tool.name);
    }
    if (selected.has(name)) selected.delete(name);
    else selected.add(name);
    const rest = current.filter((tool) => tool.server !== server);
    updateDefinition({
      ...definition,
      tools:
        selected.size === 0 ? rest : [...rest, { server, version: "*", include: [...selected] }],
    });
  }

  function toggleServer(slug: string) {
    const current = definition.tools ?? [];
    const exists = current.some((tool) => tool.server === slug);
    updateDefinition({
      ...definition,
      tools: exists
        ? current.filter((tool) => tool.server !== slug)
        : [...current, { server: slug, version: "*", include: ["*"] }],
    });
  }

  const generalTools = [
    "code",
    "shell",
    "read_file",
    "write_file",
    "list_files",
    "fetch",
    "search",
    "http",
    "inspect_table",
    "query_table",
    "sample_table",
    "save_query",
    "list_saved_queries",
    "run_saved_query",
    "export_table",
    "chart",
  ] as const;
  const dataTools = ["list_schemas", "list_tables", "describe_table", "query"] as const;
  const dataBinding = (definition.tools ?? []).find((tool) => tool.server === "data");
  const dataInclude = dataBinding?.include ?? [];
  const [schemaText, setSchemaText] = useState<string | null>(null);
  const general = (definition.tools ?? []).find((tool) => tool.server === "general");
  const generalInclude = general?.include ?? [];

  function setGeneral(include: string[], overrides = general?.overrides) {
    const rest = (definition.tools ?? []).filter((tool) => tool.server !== "general");
    updateDefinition({
      ...definition,
      tools:
        include.length === 0
          ? rest
          : [...rest, { server: "general", version: "*", include, overrides }],
    });
  }

  function toggleGeneral(name: string) {
    const selected = new Set(generalInclude.filter((item) => item !== "*"));
    if (generalInclude.includes("*") || generalInclude.includes(name)) {
      if (generalInclude.includes("*")) {
        for (const item of generalTools) selected.add(item);
      }
      selected.delete(name);
    } else {
      selected.add(name);
    }
    setGeneral([...selected]);
  }

  function setData(include: string[], overrides = dataBinding?.overrides) {
    const rest = (definition.tools ?? []).filter((tool) => tool.server !== "data");
    updateDefinition({
      ...definition,
      tools:
        include.length === 0
          ? rest
          : [...rest, { server: "data", version: "*", include, overrides }],
    });
  }

  function toggleData(name: string) {
    const selected = new Set(dataInclude.filter((item) => item !== "*"));
    if (dataInclude.includes("*") || dataInclude.includes(name)) {
      if (dataInclude.includes("*")) {
        for (const item of dataTools) selected.add(item);
      }
      selected.delete(name);
    } else {
      selected.add(name);
    }
    setData([...selected]);
  }

  function addSuggested(selection: SetupSelection): string {
    const { definition: next, added } = mergeSetup(definition, selection);
    const parts = [
      added.tools ? suggestions("addedTools", { count: added.tools }) : "",
      added.skills ? suggestions("addedSkills", { count: added.skills }) : "",
      added.collections ? suggestions("addedCollections", { count: added.collections }) : "",
    ].filter(Boolean);
    if (parts.length === 0) return suggestions("addedNothing");
    updateDefinition(next);
    const items = new Intl.ListFormat(locale, { style: "long", type: "conjunction" }).format(parts);
    return suggestions("added", { items });
  }

  function updateDefinition(next: Definition) {
    setReport(null);
    setDefinition(next);
    setYaml(definitionToYaml(next as JsonValue));
    setYamlError("");
  }

  function applyYaml(text: string) {
    setReport(null);
    setYaml(text);
    try {
      const parsed = yamlToDefinition(text);
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        throw new Error(t("yamlInvalid"));
      }
      setDefinition(parsed as Definition);
      setYamlError("");
    } catch (caught) {
      setYamlError(caught instanceof Error ? caught.message : t("yamlInvalid"));
    }
  }

  async function persistDraft() {
    if (yamlError) throw new Error(yamlError);
    await api(`/api/v1/agents/${agentId}/versions/draft`, {
      method: "PUT",
      body: JSON.stringify({ definition, changeNote: note }),
    });
  }

  async function save() {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await persistDraft();
      await api(`/api/v1/agents/${agentId}`, {
        method: "PATCH",
        body: JSON.stringify({ name, visibility }),
      });
      setNotice(detail("saved"));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : t("error"));
    } finally {
      setBusy(false);
    }
  }

  async function validate() {
    setBusy(true);
    try {
      await persistDraft();
      setReport(
        await api<ValidationReport>(`/api/v1/agents/${agentId}:validate`, {
          method: "POST",
          body: "{}",
        }),
      );
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : t("error"));
    } finally {
      setBusy(false);
    }
  }

  async function publish() {
    setBusy(true);
    setError("");
    try {
      await persistDraft();
      await api(`/api/v1/agents/${agentId}:publish`, {
        method: "POST",
        body: JSON.stringify({ changeNote: note || t("publishedNote") }),
      });
      setNote("");
      await load();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : t("error"));
    } finally {
      setBusy(false);
    }
  }

  async function rollback(version: number) {
    setBusy(true);
    setError("");
    try {
      await api(`/api/v1/agents/${agentId}:rollback`, {
        method: "POST",
        body: JSON.stringify({ version, changeNote: t("rollbackNote") }),
      });
      await load();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : t("error"));
    } finally {
      setBusy(false);
    }
  }

  async function testChat() {
    setBusy(true);
    setChatReply("");
    setError("");
    try {
      await persistDraft();
      const fresh = await api<AgentDetail>(`/api/v1/agents/${agentId}`);
      const versionId = fresh.draft?.id;
      const conversation = await api<{ id: string }>("/api/v1/conversations", {
        method: "POST",
        body: JSON.stringify({ agentVersionId: versionId }),
      });
      const posted = await api<{ run: { id: string } }>(
        `/api/v1/conversations/${conversation.id}/messages`,
        {
          method: "POST",
          body: JSON.stringify({ text: chatText }),
        },
      );
      const runId = posted.run.id;
      let summary = "";
      for (let attempt = 0; attempt < 20; attempt += 1) {
        const run = await api<{ status: string; resultSummary?: string }>(`/api/v1/runs/${runId}`);
        if (run.status === "completed" || run.status === "failed") {
          summary = run.resultSummary ?? run.status;
          break;
        }
        await new Promise((resolve) => setTimeout(resolve, 200));
      }
      setChatReply(summary || t("chatWaiting"));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : t("error"));
    } finally {
      setBusy(false);
    }
  }

  async function setTemplate(on: boolean) {
    if (!agent) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const updated = await api<Partial<AgentDetail> | null>(`/api/v1/agents/${agentId}`, {
        method: "PATCH",
        body: JSON.stringify({ isTemplate: on }),
      });
      const isTemplate = typeof updated?.isTemplate === "boolean" ? updated.isTemplate : on;
      const nextVisibility =
        updated?.visibility ?? (isTemplate ? "tenant" : (agent.visibility ?? visibility));
      setAgent({ ...agent, isTemplate, visibility: nextVisibility });
      setVisibility(nextVisibility);
      setNotice(isTemplate ? t("templateOn") : t("templateOff"));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : t("error"));
    } finally {
      setBusy(false);
    }
  }

  async function exportBundle() {
    setBusy(true);
    setError("");
    try {
      const document = await api<JsonValue>(`/api/v1/bundles:export?ids=${agentId}`, {
        headers: { accept: "application/json" },
      });
      setBundle(definitionToYaml(document));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : t("error"));
    } finally {
      setBusy(false);
    }
  }

  async function importBundle(dryRun: boolean) {
    setBusy(true);
    setError("");
    try {
      const result = await api<{ results?: { action?: string; key?: string }[] }>(
        "/api/v1/bundles:import",
        {
          method: "POST",
          body: JSON.stringify({ yamlText: importText, dryRun }),
        },
      );
      const line = (result.results ?? [])
        .map((item) => `${item.key ?? "agent"} ${item.action}`)
        .join(", ");
      setImportResult(line || t("importEmpty"));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : t("error"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <PageHeader
        actions={
          <>
            {agent ? (
              <Badge tone={statusTone(agent.disabled ? "disabled" : agent.status)}>
                {agent.disabled
                  ? t("disabled")
                  : agent.status === "published"
                    ? t("published")
                    : agent.status === "archived"
                      ? t("archived")
                      : t("draftStatus")}
              </Badge>
            ) : null}
            {agent?.isTemplate ? <Badge tone="info">{t("templateBadge")}</Badge> : null}
            {agent?.isTemplate ? null : (
              <TenantLink className="text-sm underline" href={`/chat?agent=${agent?.slug ?? ""}`}>
                {t("useInChat")}
              </TenantLink>
            )}
            <TenantLink className="text-sm underline" href={`/agents/${agentId}/evals`}>
              {t("evals")}
            </TenantLink>
            <BackButton href="/agents">{detail("back")}</BackButton>
          </>
        }
        body={agent?.description || t("editorBody")}
        title={agent?.name || t("editorTitle")}
      />
      <DetailState
        loading={loading}
        error={error}
        onRetry={agent ? undefined : () => void load()}
      />
      <ActionStatus busy={busy} notice={notice} />
      {!loading && agent ? (
        <Tabs defaultValue="configure">
          <TabsList>
            <TabsTrigger value="configure">{t("tab_configure")}</TabsTrigger>
            <TabsTrigger value="expose">{t("tab_expose")}</TabsTrigger>
          </TabsList>
          <TabsContent value="configure">
            <fieldset disabled={busy || agent.canEdit === false} className="min-w-0 space-y-6">
              <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_20rem]">
                <div className="min-w-0 space-y-6">
                  <section className="detail-panel form-sections">
                    <label className="block text-sm font-medium" htmlFor="instructions">
                      {t("instructions")}
                    </label>
                    <textarea
                      className="mt-2 min-h-48 w-full rounded-lg border border-[var(--border)] bg-[var(--card)] p-3 text-sm"
                      id="instructions"
                      onChange={(event) =>
                        updateDefinition({ ...definition, instructions: event.target.value })
                      }
                      value={definition.instructions ?? ""}
                    />
                    <label className="mt-4 block text-sm font-medium" htmlFor="agent-name">
                      {t("name")}
                    </label>
                    <Input
                      className="mt-1 max-w-md"
                      id="agent-name"
                      onChange={(event) => setName(event.target.value)}
                      value={name}
                    />
                    <label className="mt-4 block text-sm font-medium" htmlFor="agent-visibility">
                      {t("visibility")}
                    </label>
                    <select
                      aria-describedby="agent-visibility-help"
                      className="mt-1 w-full max-w-xs rounded-md border border-[var(--border)] bg-[var(--card)] px-2 py-2 text-sm"
                      disabled={agent.isTemplate === true}
                      id="agent-visibility"
                      onChange={(event) => setVisibility(event.target.value)}
                      value={visibility}
                    >
                      <option value="private">{t("visibilityPrivate")}</option>
                      {visibility === "team" ? (
                        <option value="team">{t("visibilityTeam")}</option>
                      ) : null}
                      <option value="tenant">{t("visibilityTenant")}</option>
                    </select>
                    <p
                      className="mt-1 max-w-xl text-xs text-[var(--muted-foreground)]"
                      id="agent-visibility-help"
                    >
                      {agent.isTemplate ? t("templateVisibility") : t("visibilityHelp")}
                    </p>
                    <label className="mt-4 block text-sm font-medium" htmlFor="editor-model">
                      {t("modelAlias")}
                    </label>
                    <select
                      className="mt-1 w-full max-w-xs rounded-md border border-[var(--border)] bg-[var(--card)] px-2 py-2 text-sm"
                      id="editor-model"
                      onChange={(event) =>
                        updateDefinition({
                          ...definition,
                          model: { ...definition.model, alias: event.target.value },
                        })
                      }
                      value={definition.model?.alias ?? "reasoning"}
                    >
                      <option value="reasoning">reasoning</option>
                      {aliases
                        .filter((alias) => alias !== "reasoning")
                        .map((alias) => (
                          <option key={alias} value={alias}>
                            {alias}
                          </option>
                        ))}
                    </select>
                    <label className="mt-4 block text-sm font-medium" htmlFor="editor-max-words">
                      {t("maxWords")}
                    </label>
                    <Input
                      aria-describedby="editor-max-words-help"
                      className="mt-1 w-32"
                      id="editor-max-words"
                      max={5000}
                      min={10}
                      onChange={(event) => {
                        const words = Math.floor(Number(event.target.value));
                        const { maxWords: _dropped, ...rest } = definition.output ?? {};
                        updateDefinition({
                          ...definition,
                          output:
                            event.target.value && words > 0 ? { ...rest, maxWords: words } : rest,
                        });
                      }}
                      type="number"
                      value={definition.output?.maxWords ?? ""}
                    />
                    <p
                      className="mt-1 max-w-xl text-xs text-[var(--muted-foreground)]"
                      id="editor-max-words-help"
                    >
                      {t("maxWordsHelp")}
                    </p>
                    <details className="mt-4 rounded-lg border border-[var(--border)]">
                      <summary className="cursor-pointer px-4 py-3 text-sm font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ring)]">
                        {t("toolsAndConnectors")}
                      </summary>
                      <fieldset className="min-w-0 p-4 pt-2">
                        <legend className="sr-only">{t("toolsAndConnectors")}</legend>
                        <div className="mt-2">
                          <SetupSuggestions
                            instructions={definition.instructions ?? ""}
                            onApply={addSuggested}
                          />
                        </div>
                        {servers.length === 0 ? (
                          <p className="mt-2 text-sm text-[var(--muted-foreground)]">
                            {t("noTools")}
                          </p>
                        ) : (
                          <div className="mt-2 grid gap-2 sm:grid-cols-2">
                            {servers.map((server) => (
                              <label className="flex items-center gap-2 text-sm" key={server.slug}>
                                <input
                                  checked={(definition.tools ?? []).some(
                                    (tool) => tool.server === server.slug,
                                  )}
                                  onChange={() => toggleServer(server.slug)}
                                  type="checkbox"
                                />
                                {server.name}
                              </label>
                            ))}
                          </div>
                        )}
                      </fieldset>
                    </details>
                    <details className="mt-4 rounded-lg border border-[var(--border)]">
                      <summary className="cursor-pointer px-4 py-3 text-sm font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ring)]">
                        {t("canCallAgents")}
                      </summary>
                      <fieldset className="min-w-0 p-4 pt-2">
                        <legend className="sr-only">{t("canCallAgents")}</legend>
                        <p className="mt-1 text-sm text-[var(--muted-foreground)]">
                          {t("canCallHelp")}
                        </p>
                        {peers.length === 0 ? (
                          <p className="mt-2 text-sm text-[var(--muted-foreground)]">
                            {t("noPeers")}
                          </p>
                        ) : (
                          <div className="mt-2 grid gap-2 sm:grid-cols-2">
                            {peers.map((peer) => (
                              <label className="flex items-center gap-2 text-sm" key={peer.id}>
                                <input
                                  checked={(definition.subagents?.allowed ?? []).includes(
                                    peer.slug,
                                  )}
                                  onChange={() => toggleCallee(peer.slug)}
                                  type="checkbox"
                                />
                                {peer.name}
                              </label>
                            ))}
                          </div>
                        )}
                        <label className="mt-3 flex items-center gap-2 text-sm">
                          <input
                            checked={definition.human?.enabled === true}
                            onChange={() =>
                              updateDefinition({
                                ...definition,
                                human: { enabled: definition.human?.enabled !== true },
                              })
                            }
                            type="checkbox"
                          />
                          {t("canAskPerson")}
                        </label>
                      </fieldset>
                    </details>
                    <details className="mt-4 rounded-lg border border-[var(--border)]">
                      <summary className="cursor-pointer px-4 py-3 text-sm font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ring)]">
                        {t("generalTools")}
                      </summary>
                      <fieldset className="min-w-0 p-4 pt-2">
                        <legend className="sr-only">{t("generalTools")}</legend>
                        <p className="mt-1 text-sm text-[var(--muted-foreground)]">
                          {t("generalHelp")}
                        </p>
                        <div className="mt-2 grid gap-2 sm:grid-cols-2">
                          {generalTools.map((name) => (
                            <label className="flex items-center gap-2 text-sm" key={name}>
                              <input
                                checked={
                                  generalInclude.includes("*") || generalInclude.includes(name)
                                }
                                onChange={() => toggleGeneral(name)}
                                type="checkbox"
                              />
                              {t(`tool_${name}`)}
                            </label>
                          ))}
                        </div>
                        <div className="mt-3 grid gap-3 sm:grid-cols-2">
                          <label className="block text-sm" htmlFor="general-timeout">
                            {t("toolTimeout")}
                            <Input
                              className="mt-1"
                              id="general-timeout"
                              min={1}
                              max={120}
                              onChange={(event) => {
                                const timeoutS = Number(event.target.value) || 30;
                                const include = generalInclude.length ? generalInclude : ["code"];
                                setGeneral(include.includes("*") ? [...generalTools] : include, {
                                  ...general?.overrides,
                                  code: { ...general?.overrides?.code, timeoutS },
                                  shell: { ...general?.overrides?.shell, timeoutS },
                                });
                              }}
                              type="number"
                              value={general?.overrides?.code?.timeoutS ?? 30}
                            />
                          </label>
                          <label
                            className="mt-6 flex items-center gap-2 text-sm"
                            htmlFor="general-network"
                          >
                            <input
                              checked={general?.overrides?.code?.network === true}
                              id="general-network"
                              onChange={(event) => {
                                const include = generalInclude.length
                                  ? generalInclude
                                  : ["code", "shell"];
                                setGeneral(include.includes("*") ? [...generalTools] : include, {
                                  ...general?.overrides,
                                  code: {
                                    ...general?.overrides?.code,
                                    network: event.target.checked,
                                  },
                                  shell: {
                                    ...general?.overrides?.shell,
                                    network: event.target.checked,
                                  },
                                });
                              }}
                              type="checkbox"
                            />
                            {t("toolNetwork")}
                          </label>
                        </div>
                        <label className="mt-3 block text-sm" htmlFor="general-hosts">
                          {t("allowHosts")}
                          <textarea
                            className="mt-1 min-h-16 w-full rounded-lg border border-[var(--border)] bg-[var(--card)] p-3 text-sm"
                            id="general-hosts"
                            onChange={(event) => {
                              const allowHosts = event.target.value
                                .split("\n")
                                .map((item) => item.trim())
                                .filter(Boolean);
                              const include = generalInclude.length
                                ? generalInclude
                                : ["fetch", "http"];
                              setGeneral(include.includes("*") ? [...generalTools] : include, {
                                ...general?.overrides,
                                fetch: { ...general?.overrides?.fetch, allowHosts },
                                http: { ...general?.overrides?.http, allowHosts },
                              });
                            }}
                            value={(general?.overrides?.fetch?.allowHosts ?? []).join("\n")}
                          />
                        </label>
                      </fieldset>
                    </details>
                    <details className="mt-4 rounded-lg border border-[var(--border)]">
                      <summary className="cursor-pointer px-4 py-3 text-sm font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ring)]">
                        {t("dataTools")}
                      </summary>
                      <fieldset className="min-w-0 p-4 pt-2">
                        <legend className="sr-only">{t("dataTools")}</legend>
                        <p className="mt-1 text-sm text-[var(--muted-foreground)]">
                          {t("dataHelp")}
                        </p>
                        <div className="mt-2 grid gap-2 sm:grid-cols-2">
                          {dataTools.map((name) => (
                            <label className="flex items-center gap-2 text-sm" key={name}>
                              <input
                                checked={dataInclude.includes("*") || dataInclude.includes(name)}
                                onChange={() => toggleData(name)}
                                type="checkbox"
                              />
                              {t(`tool_${name}`)}
                            </label>
                          ))}
                        </div>
                        <div className="mt-3 grid gap-3 sm:grid-cols-2">
                          <label className="block text-sm" htmlFor="data-row-limit">
                            {t("rowLimit")}
                            <Input
                              className="mt-1"
                              id="data-row-limit"
                              max={5000}
                              min={1}
                              onChange={(event) => {
                                const rowLimit = Number(event.target.value) || 1000;
                                const include = dataInclude.length ? dataInclude : ["query"];
                                setData(include.includes("*") ? [...dataTools] : include, {
                                  ...dataBinding?.overrides,
                                  query: { ...dataBinding?.overrides?.query, rowLimit },
                                });
                              }}
                              type="number"
                              value={dataBinding?.overrides?.query?.rowLimit ?? 1000}
                            />
                          </label>
                          <label className="block text-sm" htmlFor="data-schemas">
                            {t("allowedSchemas")}
                            <Input
                              className="mt-1"
                              id="data-schemas"
                              onChange={(event) => {
                                const schemas = event.target.value
                                  .split(",")
                                  .map((item) => item.trim())
                                  .filter(Boolean);
                                const include = dataInclude.length ? dataInclude : ["query"];
                                setData(include.includes("*") ? [...dataTools] : include, {
                                  ...dataBinding?.overrides,
                                  query: { ...dataBinding?.overrides?.query, schemas },
                                });
                              }}
                              value={(dataBinding?.overrides?.query?.schemas ?? []).join(", ")}
                            />
                          </label>
                        </div>
                        <label className="mt-3 block text-sm" htmlFor="data-tables">
                          {t("allowedTables")}
                          <Input
                            className="mt-1"
                            id="data-tables"
                            onChange={(event) => {
                              const tables = event.target.value
                                .split(",")
                                .map((item) => item.trim())
                                .filter(Boolean);
                              const include = dataInclude.length ? dataInclude : ["query"];
                              setData(include.includes("*") ? [...dataTools] : include, {
                                ...dataBinding?.overrides,
                                query: { ...dataBinding?.overrides?.query, tables },
                              });
                            }}
                            value={(dataBinding?.overrides?.query?.tables ?? []).join(", ")}
                          />
                        </label>
                        <label className="mt-3 block text-sm" htmlFor="output-schema">
                          {t("outputSchema")}
                          <textarea
                            className="mt-1 min-h-24 w-full rounded-lg border border-[var(--border)] bg-[var(--card)] p-3 font-mono text-xs"
                            id="output-schema"
                            onChange={(event) => {
                              const next = event.target.value;
                              setSchemaText(next);
                              try {
                                const parsed = JSON.parse(next) as Record<string, unknown>;
                                if (
                                  parsed &&
                                  typeof parsed === "object" &&
                                  !Array.isArray(parsed)
                                ) {
                                  updateDefinition({
                                    ...definition,
                                    output: { ...definition.output, jsonSchema: parsed },
                                  });
                                }
                              } catch {
                                setSchemaText(next);
                              }
                            }}
                            value={
                              schemaText ??
                              (definition.output?.jsonSchema
                                ? JSON.stringify(definition.output.jsonSchema, null, 2)
                                : "")
                            }
                          />
                          <p className="mt-1 text-sm text-[var(--muted-foreground)]">
                            {t("outputSchemaHelp")}
                          </p>
                        </label>
                      </fieldset>
                    </details>
                    <details className="mt-4 rounded-lg border border-[var(--border)]">
                      <summary className="cursor-pointer px-4 py-3 text-sm font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ring)]">
                        {t("connectorTools")}
                      </summary>
                      <fieldset className="min-w-0 p-4 pt-2">
                        <legend className="sr-only">{t("connectorTools")}</legend>
                        <p className="mt-1 text-sm text-[var(--muted-foreground)]">
                          {t("connectorToolsHelp")}{" "}
                          <TenantLink className="underline" href="/connectors">
                            {t("connectorTools")}
                          </TenantLink>
                        </p>
                        <div className="mt-3 space-y-2">
                          {[
                            ...new Set(
                              catalogue
                                .filter((tool) => tool.server === "connectors")
                                .map((tool) => tool.name.split("_")[0] ?? tool.name),
                            ),
                          ]
                            .sort()
                            .map((namespace) => (
                              <details
                                className="rounded-lg border border-[var(--border)]"
                                key={namespace}
                              >
                                <summary className="cursor-pointer px-3 py-3 text-sm font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ring)]">
                                  <Plug
                                    className="mx-2 inline-block text-[var(--muted-foreground)]"
                                    size={16}
                                    aria-hidden="true"
                                  />
                                  <span className="uppercase">{namespace}</span>
                                </summary>
                                <div className="grid gap-3 px-4 pb-4 sm:grid-cols-2">
                                  {catalogue
                                    .filter(
                                      (tool) =>
                                        tool.server === "connectors" &&
                                        (tool.name.split("_")[0] ?? tool.name) === namespace,
                                    )
                                    .map((tool) => {
                                      const binding = (definition.tools ?? []).find(
                                        (item) => item.server === "connectors",
                                      );
                                      const checked = Boolean(
                                        binding?.include?.includes("*") ||
                                          binding?.include?.includes(tool.name),
                                      );
                                      const risky = tool.risk === "W2" || tool.risk === "W3";
                                      return (
                                        <label
                                          className="flex items-center gap-2 text-sm"
                                          key={tool.name}
                                        >
                                          <input
                                            checked={checked}
                                            onChange={() => toggleTool("connectors", tool.name)}
                                            type="checkbox"
                                          />
                                          <span>
                                            {tool.name}
                                            {risky ? ` · ${t("riskyTool")}` : ""}
                                          </span>
                                        </label>
                                      );
                                    })}
                                </div>
                              </details>
                            ))}
                        </div>
                      </fieldset>
                    </details>
                    <details className="mt-4 rounded-lg border border-[var(--border)]">
                      <summary className="cursor-pointer px-4 py-3 text-sm font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ring)]">
                        {t("attachTitle")}
                      </summary>
                      <fieldset className="min-w-0 p-4 pt-2">
                        <legend className="sr-only">{t("attachTitle")}</legend>
                        <p className="mt-1 text-sm text-[var(--muted-foreground)]">
                          {t("attachHelp")}
                        </p>
                        <div className="mt-2 flex flex-wrap gap-3">
                          {["mcp", "openapi", "custom"].map((source) => {
                            const slugs = [
                              ...new Set(
                                catalogue
                                  .filter((tool) => tool.source === source)
                                  .map((tool) => tool.server),
                              ),
                            ];
                            const on =
                              slugs.length > 0 &&
                              slugs.every((slug) =>
                                (definition.tools ?? []).some((tool) => tool.server === slug),
                              );
                            return (
                              <label className="flex items-center gap-2 text-sm" key={source}>
                                <input
                                  checked={on}
                                  disabled={slugs.length === 0}
                                  onChange={() => attachServers(slugs, !on)}
                                  type="checkbox"
                                />
                                {t(`source_${source}`)}
                              </label>
                            );
                          })}
                        </div>
                        <div className="mt-3 grid gap-2">
                          {catalogue
                            .filter(
                              (tool) =>
                                tool.source === "mcp" ||
                                tool.source === "openapi" ||
                                tool.source === "custom",
                            )
                            .map((tool) => {
                              const binding = (definition.tools ?? []).find(
                                (item) => item.server === tool.server,
                              );
                              const checked = Boolean(
                                binding?.include?.includes("*") ||
                                  binding?.include?.includes(tool.name),
                              );
                              const risky = tool.risk === "W2" || tool.risk === "W3";
                              return (
                                <label
                                  className="flex items-center gap-2 text-sm"
                                  key={`${tool.server}.${tool.name}`}
                                >
                                  <input
                                    checked={checked}
                                    onChange={() => toggleTool(tool.server, tool.name)}
                                    type="checkbox"
                                  />
                                  <span>
                                    {tool.server}.{tool.name}
                                    {risky ? ` · ${t("riskyTool")}` : ""}
                                  </span>
                                </label>
                              );
                            })}
                        </div>
                      </fieldset>
                    </details>
                    <label className="mt-4 block text-sm font-medium" htmlFor="editor-skills">
                      {t("skillSlugs")}
                    </label>
                    <textarea
                      className="mt-1 min-h-20 w-full rounded-lg border border-[var(--border)] bg-[var(--card)] p-3 text-sm"
                      id="editor-skills"
                      onChange={(event) =>
                        updateDefinition({
                          ...definition,
                          skills: event.target.value
                            .split("\n")
                            .map((item) => item.trim())
                            .filter(Boolean),
                        })
                      }
                      value={(definition.skills ?? []).join("\n")}
                    />
                    <details className="mt-4 rounded-lg border border-[var(--border)]">
                      <summary className="cursor-pointer px-4 py-3 text-sm font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ring)]">
                        {t("limits")}
                      </summary>
                      <fieldset className="min-w-0 p-4 pt-2">
                        <legend className="sr-only">{t("limits")}</legend>
                        <div className="mt-2 grid gap-3 sm:grid-cols-2">
                          {(
                            [
                              ["maxSteps", t("maxSteps"), 16],
                              ["maxToolCalls", t("maxToolCalls"), 16],
                              ["maxTokens", t("maxTokens"), 80_000],
                              ["maxWallClockS", t("maxWallClock"), 600],
                              ["maxCostMicros", t("maxCost"), 4_000_000],
                            ] as const
                          ).map(([key, label, fallback]) => (
                            <label className="block text-sm" htmlFor={`limit-${key}`} key={key}>
                              {label}
                              <Input
                                className="mt-1"
                                id={`limit-${key}`}
                                min={0}
                                onChange={(event) =>
                                  setBudget(key, Number(event.target.value) || 0)
                                }
                                type="number"
                                value={budgetValue(key, fallback)}
                              />
                            </label>
                          ))}
                        </div>
                      </fieldset>
                    </details>
                  </section>
                  <div className="mt-3">
                    <Button
                      onClick={() => setAdvanced((current) => !current)}
                      type="button"
                      variant="outline"
                    >
                      {advanced ? t("hideAdvanced") : t("showAdvanced")}
                    </Button>
                  </div>
                  {advanced ? (
                    <Tabs defaultValue="instructions">
                      <TabsList>
                        {ADVANCED.map((item) => (
                          <TabsTrigger key={item} value={item}>
                            {t(`tab_${item}`)}
                          </TabsTrigger>
                        ))}
                      </TabsList>
                      <TabsContent value="instructions">
                        <p className="mt-3 text-sm text-[var(--muted-foreground)]">
                          {t("tabInstructionsHelp")}
                        </p>
                      </TabsContent>
                      <TabsContent value="model">
                        <div className="mt-3">
                          <label className="block text-sm" htmlFor="model-alias">
                            {t("modelAlias")}
                          </label>
                          <Input
                            className="mt-1 max-w-xs"
                            id="model-alias"
                            onChange={(event) =>
                              updateDefinition({
                                ...definition,
                                model: { ...definition.model, alias: event.target.value },
                              })
                            }
                            value={definition.model?.alias ?? "reasoning"}
                          />
                        </div>
                      </TabsContent>
                      <TabsContent value="tools">
                        <p className="mt-3 text-sm">
                          {(definition.tools ?? []).map((tool) => tool.server).join(", ") ||
                            t("noTools")}
                        </p>
                      </TabsContent>
                      <TabsContent value="knowledge">
                        <label className="mt-3 block text-sm" htmlFor="knowledge-slugs">
                          {t("knowledgeSlugs")}
                        </label>
                        <textarea
                          className="mt-1 min-h-24 w-full rounded-lg border border-[var(--border)] bg-[var(--card)] p-3 text-sm"
                          id="knowledge-slugs"
                          onChange={(event) =>
                            updateDefinition({
                              ...definition,
                              knowledge: {
                                ...(definition.knowledge ?? {}),
                                collections: event.target.value
                                  .split("\n")
                                  .map((item) => item.trim())
                                  .filter(Boolean),
                              },
                            })
                          }
                          value={(definition.knowledge?.collections ?? []).join("\n")}
                        />
                        <p className="mt-2 text-sm text-[var(--muted-foreground)]">
                          {t("knowledgeDefault")}
                        </p>
                      </TabsContent>
                      <TabsContent value="skills">
                        <div className="mt-3">
                          <label className="block text-sm" htmlFor="skill-slugs">
                            {t("skillSlugs")}
                          </label>
                          <textarea
                            className="mt-1 min-h-24 w-full rounded-lg border border-[var(--border)] bg-[var(--card)] p-3 text-sm"
                            id="skill-slugs"
                            onChange={(event) =>
                              updateDefinition({
                                ...definition,
                                skills: event.target.value
                                  .split("\n")
                                  .map((item) => item.trim())
                                  .filter(Boolean),
                              })
                            }
                            value={(definition.skills ?? []).join("\n")}
                          />
                          <p className="mt-2 text-sm text-[var(--muted-foreground)]">
                            {t("skillsHelp")}
                          </p>
                        </div>
                      </TabsContent>
                      <TabsContent value="subagents">
                        <div className="mt-3">
                          <label className="block text-sm" htmlFor="subagent-slugs">
                            {t("subagentSlugs")}
                          </label>
                          <textarea
                            className="mt-1 min-h-24 w-full rounded-lg border border-[var(--border)] bg-[var(--card)] p-3 text-sm"
                            id="subagent-slugs"
                            onChange={(event) =>
                              updateDefinition({
                                ...definition,
                                subagents: {
                                  ...definition.subagents,
                                  allowed: event.target.value
                                    .split("\n")
                                    .map((item) => item.trim())
                                    .filter(Boolean),
                                },
                              })
                            }
                            value={(definition.subagents?.allowed ?? []).join("\n")}
                          />
                          <div className="mt-3 flex gap-3">
                            <label className="text-sm" htmlFor="max-depth">
                              {t("maxDepth")}
                              <Input
                                className="mt-1 w-24"
                                id="max-depth"
                                min={1}
                                max={3}
                                onChange={(event) =>
                                  updateDefinition({
                                    ...definition,
                                    subagents: {
                                      ...definition.subagents,
                                      maxDepth: Number(event.target.value) || 1,
                                    },
                                  })
                                }
                                type="number"
                                value={definition.subagents?.maxDepth ?? 1}
                              />
                            </label>
                            <label className="text-sm" htmlFor="max-parallel">
                              {t("maxParallel")}
                              <Input
                                className="mt-1 w-24"
                                id="max-parallel"
                                min={1}
                                onChange={(event) =>
                                  updateDefinition({
                                    ...definition,
                                    subagents: {
                                      ...definition.subagents,
                                      maxParallel: Number(event.target.value) || 1,
                                    },
                                  })
                                }
                                max={8}
                                type="number"
                                value={definition.subagents?.maxParallel ?? 3}
                              />
                            </label>
                            <label className="text-sm" htmlFor="max-calls">
                              {t("maxCalls")}
                              <Input
                                className="mt-1 w-24"
                                id="max-calls"
                                min={1}
                                max={64}
                                onChange={(event) =>
                                  updateDefinition({
                                    ...definition,
                                    subagents: {
                                      ...definition.subagents,
                                      maxCalls: Number(event.target.value) || 16,
                                    },
                                  })
                                }
                                type="number"
                                value={definition.subagents?.maxCalls ?? 16}
                              />
                            </label>
                            <label className="text-sm" htmlFor="child-timeout">
                              {t("childTimeout")}
                              <Input
                                className="mt-1 w-24"
                                id="child-timeout"
                                min={1}
                                max={600}
                                onChange={(event) =>
                                  updateDefinition({
                                    ...definition,
                                    subagents: {
                                      ...definition.subagents,
                                      childTimeoutS: Number(event.target.value) || 45,
                                    },
                                  })
                                }
                                type="number"
                                value={definition.subagents?.childTimeoutS ?? 45}
                              />
                            </label>
                          </div>
                          <p className="mt-2 text-sm text-[var(--muted-foreground)]">
                            {t("subagentsHelp")}
                          </p>
                        </div>
                      </TabsContent>
                      <TabsContent value="yaml">
                        <textarea
                          aria-label={t("yaml")}
                          className="mt-3 min-h-48 w-full rounded-lg border border-[var(--border)] bg-[var(--card)] p-3 font-mono text-sm"
                          onChange={(event) => applyYaml(event.target.value)}
                          value={yaml}
                        />
                      </TabsContent>
                      {yamlError ? (
                        <p className="mt-2 text-sm text-[var(--destructive)]">{yamlError}</p>
                      ) : null}
                    </Tabs>
                  ) : null}
                  <MemoryReview agentId={agentId} />
                </div>
                <div className="min-w-0 space-y-6 xl:sticky xl:top-2 [&>.detail-panel]:p-5">
                  <section className="detail-panel">
                    <h2 className="text-sm font-medium">{t("publish")}</h2>
                    <Input
                      aria-label={t("changeNote")}
                      className="mt-2 max-w-md"
                      onChange={(event) => setNote(event.target.value)}
                      placeholder={t("changeNote")}
                      value={note}
                    />
                    <div className="mt-3 flex flex-wrap gap-2">
                      <Button
                        disabled={busy || !!yamlError}
                        onClick={() => void save()}
                        type="button"
                        variant="outline"
                      >
                        {t("save")}
                      </Button>
                      <Button
                        disabled={busy || !!yamlError}
                        onClick={() => void validate()}
                        type="button"
                        variant="outline"
                      >
                        {t("validate")}
                      </Button>
                      <Button
                        disabled={busy || !!yamlError}
                        onClick={() => void publish()}
                        type="button"
                      >
                        {t("publish")}
                      </Button>
                    </div>
                    {report ? (
                      <section aria-label={t("validation")} className="mt-3 text-sm">
                        <p>{report.valid ? t("valid") : t("invalid")}</p>
                        {(report.warnings ?? []).map((item) => (
                          <p key={item.msg}>{item.msg}</p>
                        ))}
                        {(report.errors ?? []).map((item) => (
                          <p key={item.msg}>{item.msg}</p>
                        ))}
                      </section>
                    ) : null}
                  </section>
                  {agent.status === "published" || agent.isTemplate ? (
                    <section className="detail-panel">
                      <h2 className="text-sm font-medium">{t("templateBadge")}</h2>
                      <label className="mt-2 flex items-start gap-2 text-sm">
                        <input
                          aria-describedby="agent-template-help"
                          checked={agent.isTemplate === true}
                          className="mt-1"
                          onChange={(event) => void setTemplate(event.target.checked)}
                          type="checkbox"
                        />
                        <span>{t("offerTemplate")}</span>
                      </label>
                      <p
                        className="mt-1 text-xs text-[var(--muted-foreground)]"
                        id="agent-template-help"
                      >
                        {t("offerTemplateHelp")}
                      </p>
                    </section>
                  ) : null}
                  <section className="detail-panel">
                    <h2 className="text-sm font-medium">{t("versions")}</h2>
                    <ul className="mt-2 space-y-2">
                      {versions.map((row) => (
                        <li className="flex items-center gap-2 text-sm" key={row.version}>
                          <span>
                            v{row.version} {row.state}
                          </span>
                          {row.state !== "draft" ? (
                            <Button
                              onClick={() => void rollback(row.version)}
                              type="button"
                              variant="ghost"
                            >
                              {t("rollback")}
                            </Button>
                          ) : null}
                        </li>
                      ))}
                    </ul>
                  </section>
                  {agent.isTemplate ? null : (
                    <section className="detail-panel">
                      <h2 className="text-sm font-medium">{t("testChat")}</h2>
                      <textarea
                        aria-label={t("testMessage")}
                        className="mt-2 min-h-20 w-full rounded-lg border border-[var(--border)] bg-[var(--card)] p-3 text-sm"
                        onChange={(event) => setChatText(event.target.value)}
                        value={chatText}
                      />
                      <Button
                        className="mt-2"
                        disabled={busy || !!yamlError || !chatText.trim()}
                        onClick={() => void testChat()}
                        type="button"
                      >
                        {t("sendTest")}
                      </Button>
                      {chatReply ? <p className="mt-3 text-sm">{chatReply}</p> : null}
                    </section>
                  )}
                </div>
              </div>
              <section className="mt-4 flex flex-wrap gap-2">
                <Button onClick={() => void exportBundle()} type="button" variant="outline">
                  {t("exportBundle")}
                </Button>
              </section>
              {bundle ? (
                <pre className="mt-3 overflow-auto rounded-lg bg-[var(--muted)] p-3 text-xs">
                  {bundle}
                </pre>
              ) : null}
              <section className="detail-panel">
                <label className="text-sm font-medium" htmlFor="import-bundle">
                  {t("importBundle")}
                </label>
                <textarea
                  className="mt-2 min-h-24 w-full rounded-lg border border-[var(--border)] bg-[var(--card)] p-3 font-mono text-xs"
                  id="import-bundle"
                  onChange={(event) => setImportText(event.target.value)}
                  value={importText}
                />
                <div className="mt-2 flex gap-2">
                  <Button
                    disabled={!importText.trim()}
                    onClick={() => void importBundle(true)}
                    type="button"
                    variant="outline"
                  >
                    {t("dryRun")}
                  </Button>
                  <Button
                    disabled={!importText.trim()}
                    onClick={() => void importBundle(false)}
                    type="button"
                  >
                    {t("importApply")}
                  </Button>
                </div>
                {importResult ? <p className="mt-2 text-sm">{importResult}</p> : null}
              </section>
            </fieldset>
          </TabsContent>
          <TabsContent value="expose">
            <label className="mb-6 flex items-start gap-2 text-sm">
              <input
                checked={definition.channels?.public === true}
                className="mt-1"
                disabled={agent.canEdit === false}
                onChange={(event) =>
                  updateDefinition({
                    ...definition,
                    channels: { ...definition.channels, public: event.target.checked },
                  })
                }
                type="checkbox"
              />
              <span>
                {t("exposePublic")}
                <span className="block text-xs text-[var(--muted-foreground)]">
                  {t("exposePublicHelp")}
                </span>
              </span>
            </label>
            <ExposePanel agentId={agentId} canEdit={agent.canEdit !== false} slug={agent.slug} />
          </TabsContent>
        </Tabs>
      ) : null}
    </div>
  );
}
