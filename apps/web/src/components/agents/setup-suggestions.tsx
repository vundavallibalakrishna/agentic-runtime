"use client";

import { Sparkles } from "lucide-react";
import { useTranslations } from "next-intl";
import { useId, useState } from "react";

import { TenantLink } from "@/components/tenant-link";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";

import type { SetupSelection, SetupSuggestion, SuggestedItem, SuggestedTool } from "./types";

type Props = {
  /** The instruction text to read. It wins over `agentId` when it is not empty. */
  instructions?: string;
  /** An agent whose saved instructions are read when `instructions` is empty. */
  agentId?: string;
  /**
   * Receives the ticked items when the person presses "Add selected". It may return a
   * short line that says what happened. Without it the suggestions are shown as
   * information only, with nothing to tick.
   */
  onApply?: (selection: SetupSelection) => string | undefined;
};

type State =
  | { phase: "idle"; notice?: string }
  | { phase: "loading" }
  | { phase: "error"; message: string }
  | { phase: "done"; result: SetupSuggestion };

function blockedByConnector(tool: SuggestedTool, connected: Set<string>): boolean {
  return Boolean(tool.connector) && !connected.has(tool.connector ?? "");
}

/** Ask the workspace's reasoning model which tools, skills and knowledge bases fit. */
export function SetupSuggestions({ instructions = "", agentId, onApply }: Props) {
  const t = useTranslations("setupSuggestions");
  const baseId = useId();
  const [state, setState] = useState<State>({ phase: "idle" });
  const [tools, setTools] = useState<Set<string>>(new Set());
  const [skills, setSkills] = useState<Set<string>>(new Set());
  const [collections, setCollections] = useState<Set<string>>(new Set());
  const text = instructions.trim();
  const canAsk = Boolean(text || agentId);
  const choosing = Boolean(onApply);

  async function suggest() {
    if (!canAsk || state.phase === "loading") return;
    setState({ phase: "loading" });
    try {
      const result = await api<SetupSuggestion>("/api/v1/agents:suggest-setup", {
        method: "POST",
        body: JSON.stringify(text ? { instructions: text } : { agentId }),
      });
      const connected = new Set(
        (result.connectors ?? []).filter((item) => item.connected).map((item) => item.slug),
      );
      setTools(
        new Set(
          (result.tools ?? [])
            .filter((tool) => !blockedByConnector(tool, connected))
            .map((tool) => tool.name),
        ),
      );
      setSkills(new Set((result.skills ?? []).map((item) => item.slug)));
      setCollections(new Set((result.collections ?? []).map((item) => item.slug)));
      setState({
        phase: "done",
        result: {
          tools: result.tools ?? [],
          connectors: result.connectors ?? [],
          skills: result.skills ?? [],
          collections: result.collections ?? [],
          missing: result.missing ?? [],
          bindings: result.bindings ?? [],
        },
      });
    } catch (caught) {
      setState({ phase: "error", message: caught instanceof Error ? caught.message : t("error") });
    }
  }

  function apply(result: SetupSuggestion) {
    if (!onApply) return;
    const notice = onApply({
      tools: result.tools
        .filter((tool) => tools.has(tool.name))
        .map((tool) => ({ name: tool.name, server: tool.server, tool: tool.tool })),
      skills: result.skills.filter((item) => skills.has(item.slug)).map((item) => item.slug),
      collections: result.collections
        .filter((item) => collections.has(item.slug))
        .map((item) => item.slug),
    });
    setState({ phase: "idle", notice });
  }

  function toggle(setter: typeof setTools, key: string) {
    setter((current) => {
      const next = new Set(current);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }

  const result = state.phase === "done" ? state.result : null;
  const connected = new Set(
    (result?.connectors ?? []).filter((item) => item.connected).map((item) => item.slug),
  );
  const connectorName = (slug: string) =>
    result?.connectors.find((item) => item.slug === slug)?.name ?? slug;
  const empty =
    result !== null &&
    result.tools.length === 0 &&
    result.connectors.length === 0 &&
    result.skills.length === 0 &&
    result.collections.length === 0;
  const ticked = tools.size + skills.size + collections.size;

  function itemRow(
    item: SuggestedItem,
    group: "skill" | "collection",
    selected: Set<string>,
    setter: typeof setTools,
  ) {
    const id = `${baseId}-${group}-${item.slug}`;
    return (
      <li className="flex items-start gap-2 text-sm" key={item.slug}>
        {choosing ? (
          <input
            aria-describedby={item.reason ? `${id}-reason` : undefined}
            checked={selected.has(item.slug)}
            className="mt-1"
            id={id}
            onChange={() => toggle(setter, item.slug)}
            type="checkbox"
          />
        ) : null}
        <div className="min-w-0">
          {choosing ? (
            <label className="font-medium" htmlFor={id}>
              {item.name}
            </label>
          ) : (
            <span className="font-medium">{item.name}</span>
          )}
          {item.reason ? (
            <p className="text-[var(--muted-foreground)]" id={`${id}-reason`}>
              {item.reason}
            </p>
          ) : null}
        </div>
      </li>
    );
  }

  return (
    <section
      aria-labelledby={`${baseId}-title`}
      className="rounded-lg border border-[var(--border)] bg-[var(--muted)] p-4"
    >
      <h3 className="flex items-center gap-2 text-sm font-semibold" id={`${baseId}-title`}>
        <Sparkles aria-hidden="true" className="size-4" />
        {t("title")}
      </h3>
      <p className="mt-1 text-sm text-[var(--muted-foreground)]">
        {choosing ? t("help") : t("helpInfo")}
      </p>
      {state.phase !== "done" ? (
        <Button
          className="mt-3"
          disabled={!canAsk || state.phase === "loading"}
          onClick={() => void suggest()}
          type="button"
          variant="outline"
        >
          {t("suggest")}
        </Button>
      ) : null}
      {!canAsk ? (
        <p className="mt-2 text-xs text-[var(--muted-foreground)]">{t("needInstructions")}</p>
      ) : null}
      <div aria-busy={state.phase === "loading"} aria-live="polite" className="mt-3">
        {state.phase === "loading" ? <p className="text-sm">{t("loading")}</p> : null}
        {state.phase === "idle" && state.notice ? <p className="text-sm">{state.notice}</p> : null}
        {state.phase === "error" ? (
          <div className="space-y-2">
            <p className="text-sm text-[var(--destructive)]">{state.message}</p>
            <Button onClick={() => void suggest()} type="button" variant="outline">
              {t("retry")}
            </Button>
          </div>
        ) : null}
        {result && empty ? <p className="text-sm">{t("empty")}</p> : null}
        {result && !empty ? (
          <div className="space-y-4">
            {result.tools.length ? (
              <div>
                <h4 className="text-sm font-semibold">{t("tools")}</h4>
                <ul className="mt-2 space-y-2">
                  {result.tools.map((tool) => {
                    const id = `${baseId}-tool-${tool.name}`;
                    const label = tool.title || tool.name;
                    const blocked = blockedByConnector(tool, connected);
                    return (
                      <li className="flex items-start gap-2 text-sm" key={tool.name}>
                        {choosing ? (
                          <input
                            aria-describedby={`${id}-reason`}
                            checked={tools.has(tool.name)}
                            className="mt-1"
                            id={id}
                            onChange={() => toggle(setTools, tool.name)}
                            type="checkbox"
                          />
                        ) : null}
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-1.5">
                            {choosing ? (
                              <label className="font-medium" htmlFor={id}>
                                {label}
                              </label>
                            ) : (
                              <span className="font-medium">{label}</span>
                            )}
                            {tool.writes ? <Badge tone="warning">{t("writes")}</Badge> : null}
                            {tool.needsApproval ? (
                              <Badge tone="info">{t("needsApproval")}</Badge>
                            ) : null}
                          </div>
                          <div id={`${id}-reason`}>
                            {tool.reason ? (
                              <p className="text-[var(--muted-foreground)]">{tool.reason}</p>
                            ) : null}
                            {blocked ? (
                              <p className="text-xs text-[var(--muted-foreground)]">
                                {t("afterConnect", {
                                  name: connectorName(tool.connector ?? ""),
                                })}
                              </p>
                            ) : null}
                          </div>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              </div>
            ) : null}
            {result.connectors.length ? (
              <div>
                <h4 className="text-sm font-semibold">{t("connectors")}</h4>
                <ul className="mt-2 space-y-2">
                  {result.connectors.map((connector) => (
                    <li className="flex flex-wrap items-center gap-2 text-sm" key={connector.slug}>
                      <span className="font-medium">{connector.name}</span>
                      <Badge tone={connector.connected ? "success" : "warning"}>
                        {connector.connected ? t("connected") : t("notConnected")}
                      </Badge>
                      {connector.connected ? null : (
                        <TenantLink
                          aria-label={t("connectLabel", { name: connector.name })}
                          className="text-[var(--primary)] underline underline-offset-2"
                          href={connector.connectPath}
                          rel="noopener"
                          target="_blank"
                        >
                          {t("connect")}
                        </TenantLink>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
            {result.skills.length ? (
              <div>
                <h4 className="text-sm font-semibold">{t("skills")}</h4>
                <ul className="mt-2 space-y-2">
                  {result.skills.map((item) => itemRow(item, "skill", skills, setSkills))}
                </ul>
              </div>
            ) : null}
            {result.collections.length ? (
              <div>
                <h4 className="text-sm font-semibold">{t("collections")}</h4>
                <ul className="mt-2 space-y-2">
                  {result.collections.map((item) =>
                    itemRow(item, "collection", collections, setCollections),
                  )}
                </ul>
              </div>
            ) : null}
          </div>
        ) : null}
        {result?.missing.length ? (
          <div className="mt-4">
            <h4 className="text-sm font-semibold">{t("missing")}</h4>
            <p className="text-xs text-[var(--muted-foreground)]">{t("missingHelp")}</p>
            <ul className="mt-1 list-disc space-y-1 pl-5 text-sm">
              {result.missing.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>
      {result ? (
        <div className="mt-4 flex flex-wrap items-center gap-3">
          {choosing && !empty ? (
            <Button disabled={ticked === 0} onClick={() => apply(result)} type="button">
              {t("addSelected")}
            </Button>
          ) : null}
          <Button onClick={() => setState({ phase: "idle" })} type="button" variant="ghost">
            {t("dismiss")}
          </Button>
        </div>
      ) : null}
    </section>
  );
}
