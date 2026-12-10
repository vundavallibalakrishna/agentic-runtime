import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { delay, HttpResponse, http } from "msw";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { BuilderScreen } from "@/components/agents/builder-screen";
import messages from "@/messages/en.json";
import { server } from "@/test/server";

const push = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
function show() {
  return render(
    <NextIntlClientProvider locale="en" messages={messages}>
      <BuilderScreen />
    </NextIntlClientProvider>,
  );
}
beforeEach(() => {
  push.mockClear();
  // No templates unless a test offers some.
  server.use(http.get("*/api/v1/agents", () => HttpResponse.json({ items: [] })));
});

describe("agent creation", () => {
  it("keeps optional controls collapsed and creates a draft for review without publishing", async () => {
    const writes: { name: string; visibility: string; definition: { model: { alias: string } } }[] =
      [];
    const publish = vi.fn();
    server.use(
      http.get("*/api/v1/model-aliases", () =>
        HttpResponse.json({
          items: [
            { alias: "workspace-chat", kind: "chat" },
            { alias: "workspace-embed", kind: "embedding" },
          ],
        }),
      ),
      http.post("*/api/v1/agents", async ({ request }) => {
        writes.push((await request.json()) as (typeof writes)[number]);
        return HttpResponse.json({ id: "draft-agent" });
      }),
      http.post("*/api/v1/agents/draft-agent:publish", () => {
        publish();
        return HttpResponse.json({});
      }),
    );
    show();
    const manual = screen.getByText(messages.agents.createForm).closest("details");
    expect(manual?.open).toBe(false);
    fireEvent.click(screen.getByText(messages.agents.createForm));
    const form = within(manual as HTMLDetailsElement);
    await waitFor(() =>
      expect(form.getByRole("button", { name: "Model alias: workspace-chat" })).toBeTruthy(),
    );
    expect(form.queryByRole("option", { name: "reasoning" })).toBeNull();
    expect(form.queryByRole("option", { name: "workspace-embed" })).toBeNull();
    expect(form.getByText("General tools · 16 selected").closest("details")?.open).toBe(false);
    fireEvent.change(form.getByLabelText("Name"), { target: { value: "  Workspace helper  " } });
    fireEvent.change(form.getByLabelText("Instructions"), {
      target: { value: "Write concise updates" },
    });
    fireEvent.click(form.getByText("General tools · 16 selected"));
    fireEvent.change(form.getByLabelText("Timeout (seconds)"), { target: { value: "121" } });
    fireEvent.submit(
      form.getByRole("button", { name: "Create draft" }).closest("form") as HTMLFormElement,
    );
    expect(writes).toHaveLength(0);
    fireEvent.change(form.getByLabelText("Timeout (seconds)"), { target: { value: "30" } });
    fireEvent.click(form.getByRole("button", { name: "Create draft" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/agents/draft-agent"));
    expect(writes).toHaveLength(1);
    expect(writes[0]?.name).toBe("Workspace helper");
    expect(writes[0]?.visibility).toBe("private");
    expect(writes[0]?.definition.model.alias).toBe("workspace-chat");
    expect(publish).not.toHaveBeenCalled();
    expect(JSON.stringify(writes)).not.toContain("skipEvalGate");
  });

  it("does not invent a selectable model when loading assignments fails", async () => {
    let attempts = 0;
    server.use(
      http.get("*/api/v1/model-aliases", () =>
        ++attempts === 1
          ? HttpResponse.json({ detail: "Models unavailable" }, { status: 503 })
          : HttpResponse.json({ items: [{ alias: "tenant-chat", kind: "chat" }] }),
      ),
    );
    show();
    fireEvent.click(screen.getByText(messages.agents.createForm));
    await screen.findByText(messages.agents.noCreateModels);
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Workspace helper" } });
    fireEvent.change(screen.getByLabelText("Instructions"), {
      target: { value: "Write concise updates" },
    });
    expect(screen.getByRole("button", { name: "Create draft" }).hasAttribute("disabled")).toBe(
      true,
    );
    expect(screen.queryByRole("option", { name: "reasoning" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Model alias: tenant-chat" })).toBeTruthy(),
    );
    expect(screen.getByRole("button", { name: "Create draft" }).hasAttribute("disabled")).toBe(
      false,
    );
  });
  it("shows which tools a description implies, as information only", async () => {
    const asked: unknown[] = [];
    server.use(
      http.get("*/api/v1/model-aliases", () => HttpResponse.json({ items: [] })),
      http.post("*/api/v1/agents:suggest-setup", async ({ request }) => {
        asked.push(await request.json());
        return HttpResponse.json({
          tools: [
            {
              name: "documents.diff",
              server: "documents",
              tool: "diff",
              title: "Compare documents",
              connector: null,
              reason: "It compares versions.",
            },
          ],
          connectors: [],
          skills: [],
          collections: [],
          missing: [],
          bindings: [],
        });
      }),
    );
    show();
    const suggest = messages.setupSuggestions.suggest;
    expect(screen.queryByRole("button", { name: suggest })).toBeNull();
    fireEvent.change(screen.getByLabelText(messages.agents.instruction), {
      target: { value: "Compare two contract versions" },
    });
    fireEvent.click(screen.getByRole("button", { name: suggest }));
    expect(await screen.findByText("Compare documents")).toBeTruthy();
    expect(asked).toEqual([{ instructions: "Compare two contract versions" }]);
    expect(
      screen.queryByRole("button", { name: messages.setupSuggestions.addSelected }),
    ).toBeNull();
  });
  it("pages and searches a large alias catalogue without mounting native options", async () => {
    server.use(
      http.get("*/api/v1/model-aliases", () =>
        HttpResponse.json({
          items: Array.from({ length: 100_000 }, (_, index) => ({
            alias: `tenant-chat-${index}`,
            kind: "chat",
          })),
        }),
      ),
    );
    show();
    fireEvent.click(screen.getByText(messages.agents.createForm));
    const trigger = await screen.findByRole("button", { name: "Model alias: tenant-chat-0" });
    expect(screen.queryAllByRole("option", { name: /tenant-chat-/ })).toHaveLength(0);
    fireEvent.click(trigger);
    let picker = within(screen.getByRole("dialog", { name: "Model alias" }));
    expect(picker.getAllByRole("listitem")).toHaveLength(25);
    fireEvent.change(picker.getByRole("searchbox"), { target: { value: "tenant-chat-99999" } });
    fireEvent.click(picker.getByRole("button", { name: "Cancel" }));
    expect(screen.getByRole("button", { name: "Model alias: tenant-chat-0" })).toBeTruthy();
    fireEvent.click(trigger);
    picker = within(screen.getByRole("dialog", { name: "Model alias" }));
    fireEvent.change(picker.getByRole("searchbox"), { target: { value: "tenant-chat-99999" } });
    expect(picker.getAllByText("tenant-chat-99999")).toHaveLength(1);
    fireEvent.click(picker.getByRole("button", { name: /tenant-chat-99999/ }));
    expect(screen.getByRole("button", { name: "Model alias: tenant-chat-99999" })).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

describe("start from a template", () => {
  it("shows a loading state, then the templates the person can copy", async () => {
    const asked: string[] = [];
    server.use(
      http.get("*/api/v1/agents", async ({ request }) => {
        asked.push(new URL(request.url).search);
        await delay(50);
        return HttpResponse.json({
          items: [
            {
              id: "tpl-1",
              slug: "gap-analysis",
              name: "Gap analysis",
              description: "Compares a policy with a standard.",
              status: "published",
              isTemplate: true,
            },
          ],
        });
      }),
    );
    show();
    expect(screen.getByRole("status", { name: messages.agents.templatesLoading })).toBeTruthy();
    expect(await screen.findByText("Compares a policy with a standard.")).toBeTruthy();
    expect(asked).toEqual(["?template=true"]);
    expect(screen.getByRole("heading", { name: "Gap analysis" })).toBeTruthy();
    expect(screen.queryByRole("status", { name: messages.agents.templatesLoading })).toBeNull();
    expect(screen.queryByText(messages.agents.templatesEmpty)).toBeNull();
  });

  it("says plainly when there are no templates and still offers a blank start", async () => {
    const created: { template?: string; slug: string; name: string }[] = [];
    server.use(
      http.get("*/api/v1/agents", () => HttpResponse.json({ items: [] })),
      http.post("*/api/v1/agents", async ({ request }) => {
        created.push((await request.json()) as (typeof created)[number]);
        return HttpResponse.json({ id: "blank-agent" });
      }),
    );
    show();
    expect(await screen.findByText(messages.agents.templatesEmpty)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: messages.agents.startBlank }));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/agents/blank-agent"));
    expect(created[0]?.template).toBe("blank");
    expect(created[0]?.slug).toMatch(/^[a-z0-9-]{2,63}$/);
  });

  it("shows an error with a retry when the templates cannot be loaded", async () => {
    let attempts = 0;
    server.use(
      http.get("*/api/v1/agents", () =>
        ++attempts === 1
          ? HttpResponse.json({ detail: "Agents unavailable" }, { status: 503 })
          : HttpResponse.json({
              items: [{ id: "tpl-1", slug: "gap", name: "Gap analysis", isTemplate: true }],
            }),
      ),
    );
    show();
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText(messages.agents.templatesError)).toBeTruthy();
    fireEvent.click(within(alert).getByRole("button", { name: "Try again" }));
    expect(
      await screen.findByRole("button", { name: "Use this template: Gap analysis" }),
    ).toBeTruthy();
    expect(screen.queryByText(messages.agents.templatesError)).toBeNull();
  });

  it("copies a template under the chosen name and opens the new agent", async () => {
    const copies: { slug: string; name: string }[] = [];
    server.use(
      http.get("*/api/v1/agents", () =>
        HttpResponse.json({
          items: [{ id: "tpl-1", slug: "gap", name: "Gap analysis", isTemplate: true }],
        }),
      ),
      http.post("*/api/v1/agents/tpl-1:duplicate", async ({ request }) => {
        copies.push((await request.json()) as (typeof copies)[number]);
        return HttpResponse.json({ id: "copy-1" });
      }),
    );
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Use this template: Gap analysis" }));
    const dialog = within(screen.getByRole("dialog", { name: "Start from Gap analysis" }));
    fireEvent.click(dialog.getByRole("button", { name: "Create agent" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/agents/copy-1"));
    expect(copies[0]?.name).toBe("Gap analysis");
    expect(copies[0]?.slug).toMatch(/^gap-analysis-[a-z0-9]+$/);
  });
});
