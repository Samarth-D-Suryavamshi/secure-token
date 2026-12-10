import { describe, expect, it } from "vitest";
import { activeToken, agentSuggestions, toolSuggestion } from "./composerUtils";

describe("#tool suggestions", () => {
  it("writes the runnable command with the required arguments as blanks", () => {
    const s = toolSuggestion({ name: "read_file", allowed_operation: "READ",
                               input_schema: { properties: { path: { type: "string" }, start_line: { type: "integer" } },
                                               required: ["path"] } });
    expect(s.label).toBe("#read_file");
    expect(s.insert).toBe('/tool read_file {"path":""}');
    expect(s.hint).toContain("reads");
  });
  it("marks tools that change the workspace", () => {
    expect(toolSuggestion({ name: "apply_patch", allowed_operation: "MUTATE", input_schema: {} }).hint).toContain("changes");
  });
});

describe("@agent suggestions", () => {
  const custom = [{ name: "careful-implementer", type: "IMPLEMENTER" }];

  it("offers custom agents first, then the built-in roles", () => {
    const all = agentSuggestions("@agent:", custom).map((s) => s.label);
    expect(all[0]).toBe("@agent:careful-implementer");
    expect(all).toContain("@agent:TESTER");
  });

  it("narrows by what was typed after @ or @agent:", () => {
    expect(agentSuggestions("@agent:care", custom).map((s) => s.label)).toEqual(["@agent:careful-implementer"]);
    expect(agentSuggestions("@tes", custom).map((s) => s.label)).toEqual(["@agent:TESTER"]);
    expect(agentSuggestions("@zzz", custom)).toEqual([]);
  });
});

describe("activeToken parsing", () => {
  it("parses @agent: token", () => {
    const r = activeToken("hello @agent:car", 16);
    expect(r?.token).toBe("@agent:car");
  });
  it("parses # tool token", () => {
    const r = activeToken("run #read", 9);
    expect(r?.token).toBe("#read");
  });
});
