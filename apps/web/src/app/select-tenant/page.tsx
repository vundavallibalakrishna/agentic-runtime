"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";

import { AuthAlert, AuthCard } from "@/components/auth-card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { isSlug, tenantHeaders, workspaceEntry } from "@/lib/tenant";

// The form checks one name at a time. It never lists the workspaces of an install.
export default function SelectTenantPage() {
  const t = useTranslations("select");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<"unknown" | "error" | null>(null);

  async function check() {
    const slug = name.trim().toLowerCase();
    if (busy || !slug) return;
    setProblem(null);
    if (!isSlug(slug)) {
      setProblem("unknown");
      return;
    }
    setBusy(true);
    try {
      const response = await fetch("/api/v1/meta", { headers: tenantHeaders(slug) });
      if (!response.ok) throw new Error(response.statusText);
      const body = (await response.json()) as { workspace?: { known?: boolean } };
      if (body.workspace?.known !== true) {
        setProblem("unknown");
        setBusy(false);
        return;
      }
      // A full load, so the proxy sees the address and that workspace's session.
      window.location.assign(
        workspaceEntry(slug, new URLSearchParams(window.location.search).get("next")),
      );
    } catch {
      setProblem("error");
      setBusy(false);
    }
  }

  return (
    <AuthCard body={t("body")} title={t("title")}>
      <form
        className="space-y-4"
        onSubmit={(event) => {
          event.preventDefault();
          void check();
        }}
      >
        <div className="space-y-1.5">
          <label className="block text-sm font-medium" htmlFor="workspace">
            {t("label")}
          </label>
          <Input
            id="workspace"
            autoCapitalize="none"
            autoComplete="organization"
            autoCorrect="off"
            spellCheck={false}
            value={name}
            onChange={(event) => setName(event.target.value)}
            required
          />
        </div>
        {problem ? <AuthAlert>{t(problem)}</AuthAlert> : null}
        <Button aria-busy={busy} className="h-10 w-full" disabled={busy} type="submit">
          {busy ? t("checking") : t("continue")}
        </Button>
      </form>
    </AuthCard>
  );
}
