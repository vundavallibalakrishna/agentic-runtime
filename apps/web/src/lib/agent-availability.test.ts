import { describe, expect, it } from "vitest";

import { isAvailableAgent } from "@/lib/agent-availability";

describe("isAvailableAgent", () => {
  it("offers a published agent that is turned on", () => {
    expect(isAvailableAgent({ status: "published", disabled: false })).toBe(true);
    expect(isAvailableAgent({ status: "published", disabled: false, isTemplate: false })).toBe(
      true,
    );
  });

  it("never offers a template, a draft or a turned-off agent", () => {
    expect(isAvailableAgent({ status: "published", disabled: false, isTemplate: true })).toBe(
      false,
    );
    expect(isAvailableAgent({ status: "draft", disabled: false })).toBe(false);
    expect(isAvailableAgent({ status: "published", disabled: true })).toBe(false);
    expect(isAvailableAgent(null)).toBe(false);
  });
});
