import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { NextIntlClientProvider } from "next-intl";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { slugFromName, UseTemplateButton } from "@/components/agents/use-template";
import messages from "@/messages/en.json";
import { server } from "@/test/server";

const push = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
beforeEach(() => push.mockClear());

const SLUG = /^[a-z0-9-]{2,63}$/;

describe("slugFromName", () => {
  it("makes a valid slug from any name", () => {
    expect(slugFromName("Gap analysis", 0)).toBe("gap-analysis-0");
    expect(slugFromName("  Ünïcode -- Name!! ", 35)).toBe("n-code-name-z");
    expect(slugFromName("!!!", 1)).toBe("agent-1");
    const long = slugFromName("a".repeat(200));
    expect(long).toMatch(SLUG);
    expect(long.length).toBeLessThanOrEqual(63);
  });
});

describe("UseTemplateButton", () => {
  it("asks for a name, copies the template and opens the new agent", async () => {
    const bodies: { slug: string; name: string }[] = [];
    server.use(
      http.post("*/api/v1/agents/:id", async ({ params, request }) => {
        expect(params.id).toBe("tpl-1:duplicate");
        bodies.push((await request.json()) as { slug: string; name: string });
        return HttpResponse.json({ id: "copy-1" });
      }),
    );
    render(
      <NextIntlClientProvider locale="en" messages={messages}>
        <UseTemplateButton template={{ id: "tpl-1", name: "Gap analysis" }} />
      </NextIntlClientProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Use this template: Gap analysis" }));
    const dialog = within(screen.getByRole("dialog", { name: "Start from Gap analysis" }));
    const field = dialog.getByLabelText("Name of your new agent") as HTMLInputElement;
    expect(field.value).toBe("Gap analysis");
    fireEvent.change(field, { target: { value: "My gap review" } });
    fireEvent.click(dialog.getByRole("button", { name: "Create agent" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/agents/copy-1"));
    expect(bodies).toHaveLength(1);
    expect(bodies[0]?.name).toBe("My gap review");
    expect(bodies[0]?.slug).toMatch(SLUG);
    expect(bodies[0]?.slug.startsWith("my-gap-review-")).toBe(true);
  });

  it("shows the refusal and stays on the page", async () => {
    server.use(
      http.post("*/api/v1/agents/:id", () =>
        HttpResponse.json({ detail: "You cannot create agents." }, { status: 403 }),
      ),
    );
    render(
      <NextIntlClientProvider locale="en" messages={messages}>
        <UseTemplateButton template={{ id: "tpl-1", name: "Gap analysis" }} />
      </NextIntlClientProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Use this template: Gap analysis" }));
    fireEvent.click(screen.getByRole("button", { name: "Create agent" }));
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByText("You cannot create agents.")).toBeTruthy();
    expect(push).not.toHaveBeenCalled();
  });
});
