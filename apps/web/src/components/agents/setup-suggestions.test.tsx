import { fireEvent, render, screen, within } from "@testing-library/react";
import { HttpResponse, http, type JsonBodyType } from "msw";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it, vi } from "vitest";

import { SetupSuggestions } from "@/components/agents/setup-suggestions";
import type { SetupSelection, SetupSuggestion } from "@/components/agents/types";
import messages from "@/messages/en.json";
import { server } from "@/test/server";

const text = messages.setupSuggestions;

const answer: SetupSuggestion = {
  tools: [
    {
      name: "documents.diff",
      server: "documents",
      tool: "diff",
      title: "Compare documents",
      riskClass: "R0",
      writes: false,
      needsApproval: false,
      connector: null,
      reason: "The work compares two versions.",
    },
    {
      name: "connectors.slack_post_message",
      server: "connectors",
      tool: "slack_post_message",
      title: "Post to Slack",
      riskClass: "W2",
      writes: true,
      needsApproval: true,
      connector: "slack",
      reason: "The summary goes to a channel.",
    },
  ],
  connectors: [
    {
      slug: "slack",
      name: "Slack",
      connected: false,
      connectPath: "/connectors/slack",
      tools: ["connectors.slack_post_message"],
    },
  ],
  skills: [{ slug: "summaries", name: "Summaries", reason: "It writes short summaries." }],
  collections: [
    { slug: "policies", name: "Policies", reason: "The answers cite policies." },
    { slug: "old-notes", name: "Old notes", reason: "Past notes may help." },
  ],
  missing: ["Sign contracts"],
  bindings: [],
};

function show(onApply?: (selection: SetupSelection) => string | undefined, instructions = "x") {
  return render(
    <NextIntlClientProvider locale="en" messages={messages}>
      <SetupSuggestions instructions={instructions} onApply={onApply} />
    </NextIntlClientProvider>,
  );
}

function answerWith(body: JsonBodyType, status = 200) {
  const bodies: unknown[] = [];
  server.use(
    http.post("*/api/v1/agents:suggest-setup", async ({ request }) => {
      bodies.push(await request.json());
      return HttpResponse.json(body, { status });
    }),
  );
  return bodies;
}

describe("setup suggestions", () => {
  it("shows a loading line, then the suggestions with their tags and a connect link", async () => {
    const bodies = answerWith(answer);
    show(() => undefined, "  Compare two contracts and post a summary to Slack  ");
    fireEvent.click(screen.getByRole("button", { name: text.suggest }));
    expect(screen.getByText(text.loading)).toBeTruthy();
    const diff = (await screen.findByLabelText("Compare documents")) as HTMLInputElement;
    expect(bodies).toEqual([{ instructions: "Compare two contracts and post a summary to Slack" }]);
    expect(diff.checked).toBe(true);
    const slack = screen.getByLabelText("Post to Slack") as HTMLInputElement;
    expect(slack.checked).toBe(false);
    const slackRow = slack.closest("li") as HTMLElement;
    expect(within(slackRow).getByText(text.writes)).toBeTruthy();
    expect(within(slackRow).getByText(text.needsApproval)).toBeTruthy();
    expect(
      within(slackRow).getByText("The agent can use this tool only after Slack is connected."),
    ).toBeTruthy();
    expect(within(diff.closest("li") as HTMLElement).queryByText(text.writes)).toBeNull();
    expect(screen.getByText(text.notConnected)).toBeTruthy();
    const link = screen.getByRole("link", { name: "Connect Slack (opens in a new tab)" });
    expect(link.getAttribute("href")).toBe("/connectors/slack");
    expect((screen.getByLabelText("Summaries") as HTMLInputElement).checked).toBe(true);
    expect((screen.getByLabelText("Policies") as HTMLInputElement).checked).toBe(true);
    expect(screen.getByText(text.missing)).toBeTruthy();
    expect(screen.getByText("Sign contracts")).toBeTruthy();
    expect(diff.closest('[aria-live="polite"]')).toBeTruthy();
  });

  it("hands back only the ticked items and shows the answer of the parent", async () => {
    answerWith(answer);
    const onApply = vi.fn(() => "Added them.");
    show(onApply);
    fireEvent.click(screen.getByRole("button", { name: text.suggest }));
    fireEvent.click(await screen.findByLabelText("Old notes"));
    fireEvent.click(screen.getByLabelText("Summaries"));
    expect(onApply).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: text.addSelected }));
    expect(onApply).toHaveBeenCalledWith({
      tools: [{ name: "documents.diff", server: "documents", tool: "diff" }],
      skills: [],
      collections: ["policies"],
    });
    expect(screen.getByText("Added them.")).toBeTruthy();
    expect(screen.queryByLabelText("Compare documents")).toBeNull();
  });

  it("shows the API detail and asks again on Try again", async () => {
    const detail = "Connect a model to the reasoning alias in Models to get suggestions.";
    const bodies = answerWith({ detail, code: "upstream_error" }, 502);
    show(() => undefined);
    fireEvent.click(screen.getByRole("button", { name: text.suggest }));
    expect(await screen.findByText(detail)).toBeTruthy();
    answerWith(answer);
    fireEvent.click(screen.getByRole("button", { name: text.retry }));
    expect(await screen.findByLabelText("Compare documents")).toBeTruthy();
    expect(bodies).toHaveLength(1);
  });

  it("says so when nothing fits and offers nothing to add", async () => {
    answerWith({ tools: [], connectors: [], skills: [], collections: [], missing: [] });
    show(() => undefined);
    fireEvent.click(screen.getByRole("button", { name: text.suggest }));
    expect(await screen.findByText(text.empty)).toBeTruthy();
    expect(screen.queryByRole("button", { name: text.addSelected })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: text.dismiss }));
    expect(screen.queryByText(text.empty)).toBeNull();
    expect(screen.getByRole("button", { name: text.suggest })).toBeTruthy();
  });

  it("shows the suggestions as information when there is nothing to apply them to", async () => {
    answerWith(answer);
    show(undefined);
    fireEvent.click(screen.getByRole("button", { name: text.suggest }));
    expect(await screen.findByText("Compare documents")).toBeTruthy();
    expect(screen.queryAllByRole("checkbox")).toHaveLength(0);
    expect(screen.queryByRole("button", { name: text.addSelected })).toBeNull();
  });

  it("waits for instructions before it asks", () => {
    show(() => undefined, "   ");
    expect(screen.getByRole("button", { name: text.suggest }).hasAttribute("disabled")).toBe(true);
    expect(screen.getByText(text.needInstructions)).toBeTruthy();
  });
});
