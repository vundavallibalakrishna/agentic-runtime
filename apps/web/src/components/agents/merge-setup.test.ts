import { describe, expect, it } from "vitest";

import { mergeSetup } from "@/components/agents/merge-setup";
import type { Definition } from "@/components/agents/types";

const none = { tools: [], skills: [], collections: [] };

describe("mergeSetup", () => {
  it("leaves a binding that gives the whole server as it is", () => {
    const definition: Definition = {
      tools: [{ server: "documents", version: "*", include: ["*"] }, { server: "web" }],
    };
    const { definition: next, added } = mergeSetup(definition, {
      ...none,
      tools: [
        { name: "documents.diff", server: "documents", tool: "diff" },
        { name: "web.fetch", server: "web", tool: "fetch" },
      ],
    });
    expect(next.tools).toEqual(definition.tools);
    expect(added.tools).toBe(0);
  });

  it("extends a binding without duplicates and keeps its overrides", () => {
    const overrides = { query: { rowLimit: 50 } };
    const definition: Definition = {
      instructions: "Answer questions",
      tools: [
        { server: "data", version: "*", include: ["query"], overrides },
        { server: "general", version: "*", include: ["code"] },
      ],
    };
    const { definition: next, added } = mergeSetup(definition, {
      ...none,
      tools: [
        { name: "data.query", server: "data", tool: "query" },
        { name: "data.list_tables", server: "data", tool: "list_tables" },
        { name: "data.list_tables", server: "data", tool: "list_tables" },
      ],
    });
    expect(next.tools).toEqual([
      { server: "data", version: "*", include: ["query", "list_tables"], overrides },
      { server: "general", version: "*", include: ["code"] },
    ]);
    expect(next.instructions).toBe("Answer questions");
    expect(added.tools).toBe(1);
    expect(definition.tools?.[0]?.include).toEqual(["query"]);
  });

  it("adds a binding for a server the agent does not have yet", () => {
    const { definition: next, added } = mergeSetup(
      { tools: [{ server: "general", version: "*", include: ["code"] }] },
      { ...none, tools: [{ name: "documents.diff", server: "documents", tool: "diff" }] },
    );
    expect(next.tools).toEqual([
      { server: "general", version: "*", include: ["code"] },
      { server: "documents", version: "*", include: ["diff"] },
    ]);
    expect(added.tools).toBe(1);
  });

  it("adds skills and knowledge bases once and keeps other knowledge settings", () => {
    const definition = {
      skills: ["summaries"],
      knowledge: { collections: ["policies"], topK: 4 },
    } as Definition;
    const { definition: next, added } = mergeSetup(definition, {
      tools: [],
      skills: ["summaries", "letters", "letters"],
      collections: ["policies", "contracts"],
    });
    expect(next.skills).toEqual(["summaries", "letters"]);
    expect(next.knowledge).toEqual({ collections: ["policies", "contracts"], topK: 4 });
    expect(added).toEqual({ tools: 0, skills: 1, collections: 1 });
  });

  it("returns the same content when nothing is new", () => {
    const definition: Definition = { skills: ["a"] };
    const { definition: next, added } = mergeSetup(definition, { ...none, skills: ["a"] });
    expect(next).toEqual(definition);
    expect(added).toEqual({ tools: 0, skills: 0, collections: 0 });
  });
});
