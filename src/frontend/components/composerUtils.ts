export type Suggestion = { label: string; insert: string; hint: string };

export const AGENT_ROLES = ["CONTEXT_CURATOR", "REVIEWER", "TESTER", "IMPLEMENTER", "PLANNER", "DOC_GENERATOR"];
export const COMMANDS: Suggestion[] = [
  { label: "/help", insert: "/help", hint: "List what you can type here (@file, #tool, @agent, \"quoted text\")" },
  { label: "/service", insert: "/service ", hint: "List, start or stop this project's local services (owners and admins)" },
  { label: "/tool", insert: "/tool ", hint: "Run one tool on the active task: /tool read_file {\"path\": \"src/app.py\"}" },
];

/** Built-in agent roles plus the project's custom agents, offered after "@" (e.g. "@imp" or "@agent:"). */
export function agentSuggestions(token: string, custom: { name: string; type: string }[]): Suggestion[] {
  const typed = token.replace(/^@(agent:)?/i, "").toLowerCase();
  const builtIn = AGENT_ROLES.map((role) => ({ label: `@agent:${role}`, insert: `@agent:${role} `,
                                              hint: `${role.toLowerCase().replace(/_/g, " ")} (built-in)` }));
  const mine = custom.map((agent) => ({ label: `@agent:${agent.name}`, insert: `@agent:${agent.name} `,
                                        hint: `custom ${agent.type.toLowerCase().replace(/_/g, " ")} agent` }));
  return [...mine, ...builtIn].filter((s) => s.label.slice(7).toLowerCase().startsWith(typed)
                                       || s.hint.startsWith(typed));
}


export type RegistryTool = { name: string; allowed_operation: string;
                      input_schema: { properties?: Record<string, { type?: string }>; required?: string[] } };

/** "#read_file" becomes the runnable command with the tool's required arguments filled in as blanks. */
export function toolSuggestion(tool: RegistryTool): Suggestion {
  const required = tool.input_schema.required ?? [];
  const args = Object.fromEntries(required.map((key) => [key, tool.input_schema.properties?.[key]?.type === "integer" ? 0 : ""]));
  return { label: `#${tool.name}`, insert: `/tool ${tool.name} ${JSON.stringify(args)}`,
           hint: `${tool.allowed_operation === "READ" ? "reads" : "changes"} the task workspace${required.length ? `; needs ${required.join(", ")}` : ""}` };
}

/** The token being typed at the caret: "@pa", "/to" or "#rea", or null. */
export function activeToken(text: string, caret: number): { token: string; start: number } | null {
  const before = text.slice(0, caret);
  const match = /(^|\s)([@/#][^\s]*)$/.exec(before);
  return match ? { token: match[2], start: caret - match[2].length } : null;
}
