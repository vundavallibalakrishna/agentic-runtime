"use client";

import { LayoutTemplate, Plus } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";

import type { AgentSummary } from "./types";
import { UseTemplateButton } from "./use-template";

/** The templates people in this workspace can copy, and a blank start. */
export function TemplateGallery({
  disabled,
  onStartBlank,
}: {
  disabled: boolean;
  onStartBlank: () => void;
}) {
  const t = useTranslations("agents");
  const [templates, setTemplates] = useState<AgentSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const page = await api<{ items?: AgentSummary[] }>("/api/v1/agents?template=true");
      setTemplates((page.items ?? []).filter((item) => item.isTemplate !== false));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : t("templatesError"));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <section aria-labelledby="template-gallery-title" className="detail-panel">
      <h2 className="text-base font-semibold" id="template-gallery-title">
        {t("templatesTitle")}
      </h2>
      <p className="mt-1 text-sm text-[var(--muted-foreground)]">{t("templatesHelp")}</p>
      <ul className="mt-4 grid gap-3 sm:grid-cols-2">
        <li className="flex flex-col rounded-lg border border-dashed border-[var(--border)] p-4">
          <h3 className="flex items-center gap-2 text-sm font-semibold">
            <Plus size={15} aria-hidden="true" />
            {t("startBlank")}
          </h3>
          <p className="mt-1 flex-1 text-sm text-[var(--muted-foreground)]">
            {t("startBlankHelp")}
          </p>
          <Button
            className="mt-3 self-start"
            disabled={disabled}
            onClick={onStartBlank}
            type="button"
            variant="outline"
          >
            {t("startBlank")}
          </Button>
        </li>
        {!loading && !error
          ? templates.map((template) => (
              <li
                className="flex flex-col rounded-lg border border-[var(--border)] p-4"
                key={template.id}
              >
                <h3 className="flex items-center gap-2 text-sm font-semibold">
                  <LayoutTemplate size={15} aria-hidden="true" />
                  {template.name}
                </h3>
                <p className="mt-1 line-clamp-2 flex-1 text-sm text-[var(--muted-foreground)]">
                  {template.description || t("noDescription")}
                </p>
                <UseTemplateButton className="mt-3 self-start" template={template} />
              </li>
            ))
          : null}
      </ul>
      {loading ? (
        <div
          aria-busy="true"
          aria-label={t("templatesLoading")}
          className="mt-3 grid gap-3 sm:grid-cols-2"
          role="status"
        >
          {[0, 1].map((id) => (
            <Skeleton className="h-28 w-full" key={id} />
          ))}
        </div>
      ) : null}
      {error ? (
        <div className="mt-3 rounded-lg border border-[var(--border)] p-4" role="alert">
          <p className="text-sm text-[var(--destructive)]">{t("templatesError")}</p>
          {error !== t("templatesError") ? (
            <p className="mt-1 text-sm text-[var(--muted-foreground)]">{error}</p>
          ) : null}
          <Button className="mt-3" onClick={() => void load()} type="button" variant="outline">
            {t("retry")}
          </Button>
        </div>
      ) : null}
      {!loading && !error && templates.length === 0 ? (
        <p className="mt-3 text-sm text-[var(--muted-foreground)]">{t("templatesEmpty")}</p>
      ) : null}
    </section>
  );
}
