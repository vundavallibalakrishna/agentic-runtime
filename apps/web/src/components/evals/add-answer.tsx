"use client";

import { useTranslations } from "next-intl";
import { useId, useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, type DisplayError } from "@/lib/api";

type Collection = { id: string; slug?: string | null; name?: string | null };
type Loaded = { question: string; collections: Collection[] };

const fieldClass =
  "mt-1 min-h-24 w-full rounded-lg border border-[var(--border)] bg-[var(--card)] p-3 text-sm";
const selectClass =
  "mt-1 h-10 w-full rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 text-sm";

const record = (value: unknown): Record<string, unknown> =>
  value && typeof value === "object" ? (value as Record<string, unknown>) : {};

/** The knowledge bases the agent's published version reads, by slug. */
function agentSlugs(agent: unknown): string[] {
  const row = record(agent);
  const definition = record(record(row.publishedVersion).definition ?? row.definition);
  const slugs = record(definition.knowledge).collections;
  return Array.isArray(slugs) ? slugs.filter((item) => typeof item === "string") : [];
}

/**
 * The question a case asks. A follow-up ("how long before someone answers") means nothing
 * on its own, so every message of the conversation is kept; the person may shorten it.
 */
function caseQuestion(cases: unknown, caseId: string): string {
  const items = record(cases).items;
  const found = Array.isArray(items) ? items.map(record).find((row) => row.id === caseId) : null;
  const messages = record(found?.input).messages;
  if (!Array.isArray(messages)) return "";
  return messages
    .filter((item): item is string => typeof item === "string" && Boolean(item.trim()))
    .map((item) => item.trim())
    .join(" ");
}

/** The same question always names the same document, so a new answer replaces the old one. */
async function answerKey(question: string): Promise<string> {
  const plain = question.trim().toLocaleLowerCase().replace(/\s+/g, " ");
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(plain));
  const hex = Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0"));
  return `answer:${hex.join("").slice(0, 24)}`;
}

/**
 * Give the agent the right answer to a question it did not answer well. The answer is
 * saved to the agent's knowledge base as a short document led by the question, and the
 * question can then be checked again on its own.
 */
export function AddAnswer({
  suiteId,
  caseId,
  agentId,
  onCheck,
}: {
  suiteId: string;
  caseId: string;
  agentId: string;
  onCheck: (runId: string) => void;
}) {
  const t = useTranslations("evals.addAnswer");
  const id = useId();
  const [open, setOpen] = useState(false);
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState("");
  const [collection, setCollection] = useState("");
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<DisplayError>("");

  async function start() {
    setOpen(true);
    setError("");
    if (loaded) return;
    setBusy(true);
    try {
      const [cases, agent, collections] = await Promise.all([
        api<unknown>(`/api/v1/eval-suites/${encodeURIComponent(suiteId)}/cases`),
        api<unknown>(`/api/v1/agents/${encodeURIComponent(agentId)}`),
        api<unknown>("/api/v1/knowledge/collections"),
      ]);
      const slugs = new Set(agentSlugs(agent).map((slug) => slug.toLocaleLowerCase()));
      const rows = record(collections).items;
      const readable = (Array.isArray(rows) ? rows.map(record) : [])
        .filter((row) => typeof row.id === "string")
        .map((row) => row as unknown as Collection)
        .filter((row) => slugs.has(String(row.slug ?? "").toLocaleLowerCase()));
      const asked = caseQuestion(cases, caseId);
      setLoaded({ question: asked, collections: readable });
      setQuestion(asked);
      setCollection(readable[0]?.id ?? "");
    } catch (caught) {
      setError(caught instanceof Error ? caught : t("loadError"));
    } finally {
      setBusy(false);
    }
  }

  async function save() {
    if (!question.trim() || !answer.trim() || !collection) return;
    setBusy(true);
    setError("");
    try {
      await api(`/api/v1/knowledge/collections/${encodeURIComponent(collection)}/members`, {
        method: "POST",
        body: JSON.stringify({
          kind: "text",
          title: question.trim(),
          text: answer.trim(),
          externalId: await answerKey(question),
        }),
      });
      setSaved(true);
    } catch (caught) {
      setError(caught instanceof Error ? caught : t("saveError"));
    } finally {
      setBusy(false);
    }
  }

  async function check() {
    setBusy(true);
    setError("");
    try {
      const run = await api<{ id?: string }>(
        `/api/v1/eval-suites/${encodeURIComponent(suiteId)}:run`,
        {
          method: "POST",
          body: JSON.stringify({ agentId, agentVersionRef: "published", caseIds: [caseId] }),
        },
      );
      if (run.id) onCheck(run.id);
    } catch (caught) {
      setError(caught instanceof Error ? caught : t("checkError"));
    } finally {
      setBusy(false);
    }
  }

  if (!open)
    return (
      <Button type="button" variant="outline" className="mt-2" onClick={() => void start()}>
        {t("open")}
      </Button>
    );
  const none = loaded !== null && loaded.collections.length === 0;
  return (
    <div className="mt-3 space-y-3 rounded-lg border border-[var(--border)] p-3">
      <p className="text-sm text-[var(--muted-foreground)]">{t("hint")}</p>
      {busy && !loaded ? (
        <p role="status" className="text-sm">
          {t("loading")}
        </p>
      ) : null}
      {none ? <p className="text-sm">{t("noKnowledge")}</p> : null}
      {loaded && !none && !saved ? (
        <form
          className="space-y-3"
          onSubmit={(event) => {
            event.preventDefault();
            void save();
          }}
        >
          <label className="block text-sm" htmlFor={`${id}-question`}>
            {t("question")}
            <Input
              id={`${id}-question`}
              className="mt-1"
              required
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
            />
          </label>
          <label className="block text-sm" htmlFor={`${id}-answer`}>
            {t("answer")}
            <textarea
              id={`${id}-answer`}
              className={fieldClass}
              required
              value={answer}
              onChange={(event) => setAnswer(event.target.value)}
            />
          </label>
          {loaded.collections.length > 1 ? (
            <label className="block text-sm" htmlFor={`${id}-collection`}>
              {t("collection")}
              <select
                id={`${id}-collection`}
                className={selectClass}
                value={collection}
                onChange={(event) => setCollection(event.target.value)}
              >
                {loaded.collections.map((row) => (
                  <option key={row.id} value={row.id}>
                    {row.name || row.slug || row.id}
                  </option>
                ))}
              </select>
            </label>
          ) : null}
          <div className="flex flex-wrap gap-2">
            <Button type="submit" disabled={busy || !question.trim() || !answer.trim()}>
              {t("save")}
            </Button>
            <Button type="button" variant="outline" onClick={() => setOpen(false)}>
              {t("cancel")}
            </Button>
          </div>
        </form>
      ) : null}
      {saved ? (
        <div className="space-y-2">
          <p role="status" className="text-sm">
            {t("saved")}
          </p>
          <Button type="button" disabled={busy} onClick={() => void check()}>
            {t("check")}
          </Button>
        </div>
      ) : null}
      {error ? (
        <p role="alert" className="text-sm text-[var(--destructive)]">
          {typeof error === "string" ? error : error.message}
        </p>
      ) : null}
    </div>
  );
}
