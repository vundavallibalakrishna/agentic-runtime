import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { NextIntlClientProvider } from "next-intl";
import { expect, it, vi } from "vitest";

import { AgentEditor } from "@/components/agents/editor";
import messages from "@/messages/en.json";
import { server } from "@/test/server";

vi.mock("next/navigation", () => ({
  useParams: () => ({ id: "agent-1" }),
  useRouter: () => ({ push: vi.fn() }),
}));

it("adds the chosen suggestions to the draft, asking with the unsaved instructions", async () => {
  const asked: unknown[] = [];
  const saved: { definition: { tools?: unknown[]; knowledge?: unknown } }[] = [];
  server.use(
    http.get("*/api/v1/agents/agent-1", () =>
      HttpResponse.json({
        id: "agent-1",
        slug: "helper",
        name: "Helper",
        canEdit: true,
        draft: {
          definition: {
            instructions: "Saved text",
            tools: [{ server: "data", version: "*", include: ["query"] }],
          },
        },
      }),
    ),
    http.get("*/api/v1/agents/agent-1/versions", () => HttpResponse.json({ items: [] })),
    http.get("*/api/v1/agents/agent-1/memory", () => HttpResponse.json({ items: [] })),
    http.get("*/api/v1/agents", () => HttpResponse.json({ items: [] })),
    http.get("*/api/v1/tool-servers", () => HttpResponse.json({ items: [] })),
    http.get("*/api/v1/tools", () => HttpResponse.json({ items: [] })),
    http.get("*/api/v1/model-aliases", () => HttpResponse.json({ items: [] })),
    http.post("*/api/v1/agents:suggest-setup", async ({ request }) => {
      asked.push(await request.json());
      return HttpResponse.json({
        tools: [
          {
            name: "data.list_tables",
            server: "data",
            tool: "list_tables",
            title: "List tables",
            connector: null,
            reason: "It looks at tables.",
          },
        ],
        connectors: [],
        skills: [],
        collections: [{ slug: "policies", name: "Policies", reason: "It cites policies." }],
        missing: [],
        bindings: [],
      });
    }),
    http.put("*/api/v1/agents/agent-1/versions/draft", async ({ request }) => {
      saved.push((await request.json()) as (typeof saved)[number]);
      return HttpResponse.json({});
    }),
    http.patch("*/api/v1/agents/agent-1", () => HttpResponse.json({})),
  );
  render(
    <NextIntlClientProvider locale="en" messages={messages}>
      <AgentEditor />
    </NextIntlClientProvider>,
  );
  const instructions = await screen.findByLabelText(messages.agents.instructions);
  fireEvent.change(instructions, { target: { value: "List the tables and cite policies" } });
  fireEvent.click(screen.getByText(messages.agents.toolsAndConnectors, { selector: "summary" }));
  fireEvent.click(screen.getByRole("button", { name: messages.setupSuggestions.suggest }));
  fireEvent.click(
    await screen.findByRole("button", { name: messages.setupSuggestions.addSelected }),
  );
  expect(asked).toEqual([{ instructions: "List the tables and cite policies" }]);
  expect(
    screen.getByText("Added 1 tool and 1 knowledge base. Save the draft to keep them."),
  ).toBeTruthy();
  expect(saved).toHaveLength(0);
  fireEvent.click(screen.getByRole("button", { name: messages.agents.save }));
  await waitFor(() => expect(saved).toHaveLength(1));
  expect(saved[0]?.definition.tools).toEqual([
    { server: "data", version: "*", include: ["query", "list_tables"] },
  ]);
  expect(saved[0]?.definition.knowledge).toEqual({ collections: ["policies"] });
});
