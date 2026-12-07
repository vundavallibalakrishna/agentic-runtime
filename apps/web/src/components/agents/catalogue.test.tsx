import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, expect, it, vi } from "vitest";

import { AgentCatalogue } from "@/components/agents/catalogue";
import messages from "@/messages/en.json";

const requests = vi.hoisted(() => ({ api: vi.fn() }));
vi.mock("@/lib/api", () => ({ api: requests.api }));
const session = vi.hoisted(() => ({ permissions: [] as string[] }));
vi.mock("@/lib/session", () => ({ loadSession: () => Promise.resolve(session) }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  session.permissions = [];
});

it("keeps a newer search result when an older request finishes later", async () => {
  let finishOld: (value: unknown) => void = () => undefined;
  const old = new Promise((resolve) => {
    finishOld = resolve;
  });
  requests.api.mockImplementation((path: string) => {
    if (path.includes("q=old")) return old;
    return Promise.resolve({
      items: [
        {
          id: path.includes("q=new") ? "new" : "initial",
          name: path.includes("q=new") ? "Latest agent" : "Initial agent",
        },
      ],
    });
  });
  render(
    <NextIntlClientProvider locale="en" messages={messages}>
      <AgentCatalogue />
    </NextIntlClientProvider>,
  );
  await screen.findByRole("link", { name: "Initial agent" });
  fireEvent.change(screen.getByRole("textbox", { name: "Search agents" }), {
    target: { value: "old" },
  });
  await waitFor(() =>
    expect(requests.api).toHaveBeenCalledWith("/api/v1/agents?q=old&template=false"),
  );
  fireEvent.change(screen.getByRole("textbox", { name: "Search agents" }), {
    target: { value: "new" },
  });
  await screen.findByRole("link", { name: "Latest agent" });
  await act(async () => {
    finishOld({ items: [{ id: "old", name: "Stale agent" }] });
    await old;
  });
  expect(screen.getByRole("link", { name: "Latest agent" })).toBeTruthy();
  expect(screen.queryByRole("link", { name: "Stale agent" })).toBeNull();
});

it("lists ordinary agents first and templates on their own view, without a chat button", async () => {
  session.permissions = ["agents:create", "chat:use"];
  requests.api.mockImplementation((path: string) =>
    Promise.resolve({
      items: path.includes("template=true")
        ? [
            {
              id: "tpl",
              name: "Gap analysis",
              status: "published",
              disabled: false,
              isTemplate: true,
              canEdit: true,
            },
            {
              id: "tpl-2",
              name: "Read only template",
              status: "published",
              disabled: false,
              isTemplate: true,
              canEdit: false,
            },
          ]
        : [{ id: "agent", name: "Helper", status: "published", disabled: false }],
    }),
  );
  render(
    <NextIntlClientProvider locale="en" messages={messages}>
      <AgentCatalogue />
    </NextIntlClientProvider>,
  );
  await screen.findByRole("link", { name: "Helper" });
  expect(requests.api).toHaveBeenCalledWith("/api/v1/agents?template=false");
  expect(screen.getByRole("button", { name: "Chat" })).toBeTruthy();
  const agentsView = screen.getByRole("button", { name: "Agents" });
  expect(agentsView.getAttribute("aria-pressed")).toBe("true");

  fireEvent.click(screen.getByRole("button", { name: "Templates" }));
  await screen.findByRole("link", { name: "Gap analysis" });
  expect(requests.api).toHaveBeenCalledWith("/api/v1/agents?template=true");
  expect(screen.getByRole("button", { name: "Templates" }).getAttribute("aria-pressed")).toBe(
    "true",
  );
  expect(screen.queryByRole("button", { name: "Chat" })).toBeNull();
  expect(screen.queryByRole("combobox", { name: "Status" })).toBeNull();
  expect(screen.getByRole("button", { name: "Use this template: Gap analysis" })).toBeTruthy();
  // Someone who cannot edit a template sees its name, not a link to its page.
  expect(screen.getByText("Read only template")).toBeTruthy();
  expect(screen.queryByRole("link", { name: "Read only template" })).toBeNull();
});

it("says plainly when the workspace offers no templates", async () => {
  requests.api.mockResolvedValue({ items: [] });
  render(
    <NextIntlClientProvider locale="en" messages={messages}>
      <AgentCatalogue />
    </NextIntlClientProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Templates" }));
  expect(await screen.findByText(messages.agents.templatesEmpty)).toBeTruthy();
});
