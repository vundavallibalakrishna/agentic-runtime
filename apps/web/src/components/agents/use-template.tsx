"use client";

import { useTranslations } from "next-intl";
import { useId, useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import { useTenantRouter } from "@/lib/use-tenant-router";

import type { AgentSummary } from "./types";

/**
 * A slug for a new agent: lower-case letters, digits and hyphens, 2 to 63 characters.
 * A short time suffix keeps two copies of the same name apart.
 */
export function slugFromName(name: string, now: number = Date.now()): string {
  const base =
    name
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "")
      .slice(0, 40)
      .replace(/-+$/g, "") || "agent";
  return `${base}-${now.toString(36)}`.slice(0, 63);
}

type Props = {
  template: Pick<AgentSummary, "id" | "name">;
  className?: string;
  variant?: "default" | "outline";
};

/** "Use this template": asks for a name, copies the template and opens the new agent. */
export function UseTemplateButton({ template, className, variant = "default" }: Props) {
  const t = useTranslations("agents");
  const router = useTenantRouter();
  const fieldId = useId();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState(template.name);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const ready = name.trim().length >= 2 && !busy;

  async function create() {
    if (!ready) return;
    setBusy(true);
    setError("");
    try {
      const created = await api<{ id: string }>(
        `/api/v1/agents/${encodeURIComponent(template.id)}:duplicate`,
        {
          method: "POST",
          body: JSON.stringify({ slug: slugFromName(name), name: name.trim() }),
        },
      );
      router.push(`/agents/${created.id}`);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : t("error"));
      setBusy(false);
    }
  }

  return (
    <>
      <Button
        aria-label={t("useTemplateFor", { name: template.name })}
        className={className}
        onClick={() => {
          setName(template.name);
          setError("");
          setOpen(true);
        }}
        type="button"
        variant={variant}
      >
        {t("useTemplate")}
      </Button>
      <Dialog
        open={open}
        onOpenChange={(next) => {
          if (!busy) setOpen(next);
        }}
      >
        <DialogContent
          title={t("useTemplateTitle", { name: template.name })}
          footer={
            <div className="flex flex-wrap justify-end gap-2">
              <Button
                disabled={busy}
                onClick={() => setOpen(false)}
                type="button"
                variant="outline"
              >
                {t("cancel")}
              </Button>
              <Button disabled={!ready} form={`${fieldId}-form`} type="submit">
                {t("createFromTemplate")}
              </Button>
            </div>
          }
        >
          <form
            id={`${fieldId}-form`}
            className="mt-3"
            onSubmit={(event) => {
              event.preventDefault();
              void create();
            }}
          >
            <p className="text-sm text-[var(--muted-foreground)]">{t("useTemplateHelp")}</p>
            <label className="mt-4 block text-sm font-medium" htmlFor={fieldId}>
              {t("newAgentName")}
            </label>
            <Input
              className="mt-1"
              disabled={busy}
              id={fieldId}
              maxLength={200}
              minLength={2}
              onChange={(event) => setName(event.target.value)}
              required
              value={name}
            />
            {busy ? (
              <p className="mt-3 text-sm" role="status">
                {t("creatingFromTemplate")}
              </p>
            ) : null}
            {error ? (
              <p className="mt-3 text-sm text-[var(--destructive)]" role="alert">
                {error}
              </p>
            ) : null}
          </form>
        </DialogContent>
      </Dialog>
    </>
  );
}
