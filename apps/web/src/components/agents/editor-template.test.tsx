import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it, vi } from "vitest";

import { AgentEditor } from "@/components/agents/editor";
import messages from "@/messages/en.json";
import { server } from "@/test/server";

vi.mock("next/navigation", () => ({
  useParams: () => ({ id: "agent" }),
  usePathname: () => "/agents/agent",
  useRouter: () => ({ push: vi.fn() }),
}));
vi.mock("next/dynamic", () => ({ default: () => () => null }));

function serve(agent: Record<string, unknown>, patch: (body: Record<string, unknown>) => Response) {
  server.use(
    http.get("*/api/v1/agents/agent", () =>
      HttpResponse.json({
        id: "agent",
        slug: "helper",
        name: "Helper",
        canEdit: true,
        visibility: "private",
        published: { definition: { instructions: "Answer questions." } },
        ...agent,
      }),
    ),
    http.get("*/api/v1/agents/agent/versions", () => HttpResponse.json({ items: [] })),
    http.get("*/api/v1/agents/agent/memory", () => HttpResponse.json({ items: [] })),
    http.patch("*/api/v1/agents/agent", async ({ request }) =>
      patch((await request.json()) as Record<string, unknown>),
    ),
  );
}

function show() {
  return render(
    <NextIntlClientProvider locale="en" messages={messages}>
      <AgentEditor />
    </NextIntlClientProvider>,
  );
}

describe("offer as a template", () => {
  it("turns a published agent into a template and back", async () => {
    const sent: Record<string, unknown>[] = [];
    serve({ status: "published", isTemplate: false }, (body) => {
      sent.push(body);
      return HttpResponse.json({ id: "agent" });
    });
    show();
    const offer = (await screen.findByRole("checkbox", {
      name: messages.agents.offerTemplate,
    })) as HTMLInputElement;
    expect(offer.checked).toBe(false);
    expect(screen.getByRole("link", { name: messages.agents.useInChat })).toBeTruthy();
    expect(screen.getByRole("heading", { name: messages.agents.testChat })).toBeTruthy();

    fireEvent.click(offer);
    expect(await screen.findByText(messages.agents.templateOn)).toBeTruthy();
    expect(sent).toEqual([{ isTemplate: true }]);
    expect(offer.checked).toBe(true);
    expect(screen.getAllByText(messages.agents.templateBadge).length).toBeGreaterThan(0);
    const who = screen.getByLabelText("Who can use it") as HTMLSelectElement;
    expect(who.disabled).toBe(true);
    expect(who.value).toBe("tenant");
    expect(screen.getByText(messages.agents.templateVisibility)).toBeTruthy();
    expect(screen.queryByRole("link", { name: messages.agents.useInChat })).toBeNull();
    expect(screen.queryByRole("heading", { name: messages.agents.testChat })).toBeNull();

    fireEvent.click(offer);
    expect(await screen.findByText(messages.agents.templateOff)).toBeTruthy();
    expect(sent).toEqual([{ isTemplate: true }, { isTemplate: false }]);
    await waitFor(() => expect(offer.checked).toBe(false));
    expect((screen.getByLabelText("Who can use it") as HTMLSelectElement).disabled).toBe(false);
    expect(screen.getByRole("link", { name: messages.agents.useInChat })).toBeTruthy();
  });

  it("shows the reason when the service refuses", async () => {
    serve({ status: "published", isTemplate: false }, () =>
      HttpResponse.json(
        { detail: "You need the right to publish agents to offer a template." },
        { status: 403 },
      ),
    );
    show();
    const offer = (await screen.findByRole("checkbox", {
      name: messages.agents.offerTemplate,
    })) as HTMLInputElement;
    fireEvent.click(offer);
    expect(
      await screen.findByText("You need the right to publish agents to offer a template."),
    ).toBeTruthy();
    await waitFor(() => expect(offer.checked).toBe(false));
  });

  it("does not offer the choice for a draft", async () => {
    serve({ status: "draft", published: null, draft: { definition: {} } }, () =>
      HttpResponse.json({}),
    );
    show();
    await screen.findByLabelText("Who can use it");
    expect(screen.queryByRole("checkbox", { name: messages.agents.offerTemplate })).toBeNull();
  });
});
