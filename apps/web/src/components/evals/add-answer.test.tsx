import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AddAnswer } from "@/components/evals/add-answer";
import messages from "@/messages/en.json";
import { server } from "@/test/server";

const text = messages.evals.addAnswer;

function show(onCheck = vi.fn()) {
  render(
    <NextIntlClientProvider locale="en" messages={messages}>
      <AddAnswer suiteId="suite" caseId="case" agentId="agent" onCheck={onCheck} />
    </NextIntlClientProvider>,
  );
  return onCheck;
}

function serve(collections: string[]) {
  server.use(
    http.get("*/api/v1/eval-suites/suite/cases", () =>
      HttpResponse.json({
        items: [{ id: "case", input: { messages: ["Hi", "Which offices are there?"] } }],
      }),
    ),
    http.get("*/api/v1/agents/agent", () =>
      HttpResponse.json({ publishedVersion: { definition: { knowledge: { collections } } } }),
    ),
    http.get("*/api/v1/knowledge/collections", () =>
      HttpResponse.json({
        items: [
          { id: "kb-site", slug: "site", name: "Site" },
          { id: "kb-other", slug: "other", name: "Other" },
        ],
      }),
    ),
  );
}

afterEach(() => cleanup());

describe("AddAnswer", () => {
  it("saves the answer led by the question and checks that question again", async () => {
    serve(["site"]);
    const saved: unknown[] = [];
    const started: unknown[] = [];
    server.use(
      http.post("*/api/v1/knowledge/collections/kb-site/members", async ({ request }) => {
        saved.push(await request.json());
        return HttpResponse.json({ result: "added" });
      }),
      http.post("*/api/v1/eval-suites/suite:run", async ({ request }) => {
        started.push(await request.json());
        return HttpResponse.json({ id: "run-2" }, { status: 202 });
      }),
    );
    const onCheck = show();
    fireEvent.click(screen.getByRole("button", { name: text.open }));
    const question = await screen.findByLabelText(text.question);
    // A follow-up keeps the conversation it follows, so the saved question stands alone.
    expect((question as HTMLInputElement).value).toBe("Hi Which offices are there?");
    // One knowledge base: nothing to choose.
    expect(screen.queryByLabelText(text.collection)).toBeNull();
    fireEvent.change(screen.getByLabelText(text.answer), {
      target: { value: "London and Dublin." },
    });
    fireEvent.click(screen.getByRole("button", { name: text.save }));
    await screen.findByText(text.saved);
    expect(saved).toHaveLength(1);
    const body = saved[0] as Record<string, string>;
    expect(body.kind).toBe("text");
    expect(body.title).toBe("Hi Which offices are there?");
    expect(body.text).toBe("London and Dublin.");
    expect(body.externalId).toMatch(/^answer:[0-9a-f]{24}$/);
    fireEvent.click(screen.getByRole("button", { name: text.check }));
    await waitFor(() => expect(onCheck).toHaveBeenCalledWith("run-2"));
    expect(started).toEqual([
      { agentId: "agent", agentVersionRef: "published", caseIds: ["case"] },
    ]);
  });

  it("asks which knowledge base when the agent reads more than one", async () => {
    serve(["site", "other"]);
    show();
    fireEvent.click(screen.getByRole("button", { name: text.open }));
    expect(((await screen.findByLabelText(text.collection)) as HTMLSelectElement).value).toBe(
      "kb-site",
    );
  });

  it("says so when the agent reads no knowledge base", async () => {
    serve([]);
    show();
    fireEvent.click(screen.getByRole("button", { name: text.open }));
    await screen.findByText(text.noKnowledge);
    expect(screen.queryByLabelText(text.answer)).toBeNull();
  });
});
