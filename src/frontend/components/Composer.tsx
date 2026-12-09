import { ChangeEvent, FormEvent, KeyboardEvent, useEffect, useRef, useState } from "react";
import { api } from "../api";
import { Project, Task } from "../types";
import { PlusIcon, SendIcon, StopIcon, TerminalIcon } from "./Icons";

type ComposerProps = {
  promptText: string;
  onChangePrompt: (text: string) => void;
  onSubmitPrompt: () => Promise<void>;
  activeProject: Project | null;
  activeTask: Task | null;
  routingPolicy: "fixed" | "cost_transfer";
  showToolRunner: boolean;
  onToggleToolRunner: () => void;
  onToggleRoutingPolicy: () => void;
  onOpenSettings: () => void;
  submitting: boolean;
  /** Stop the model call or agent steps this screen is waiting on. */
  onStop: () => Promise<void>;
  attachments: File[];
  onAttach: (files: File[]) => void;
  onRemoveAttachment: (index: number) => void;
  placeholder?: string;
};

type Suggestion = { label: string; insert: string; hint: string };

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

const ACCEPT = ".txt,.md,.json,.yaml,.yml,.csv,.toml,.py,.js,.jsx,.ts,.tsx,.java,.go,.rs,.rb,.php,.cs,.c,.h,.cpp,"
  + ".sql,.sh,.html,.css,.xml,.pdf,.docx,.png,.jpg,.jpeg,.webp,.zip";

type RegistryTool = { name: string; allowed_operation: string;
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

export function Composer({
  promptText, onChangePrompt, onSubmitPrompt, activeProject, activeTask, routingPolicy, showToolRunner,
  onToggleToolRunner, onToggleRoutingPolicy, onOpenSettings, submitting, onStop, attachments, onAttach, onRemoveAttachment,
  placeholder,
}: ComposerProps) {
  const input = useRef<HTMLTextAreaElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const [token, setToken] = useState<{ token: string; start: number } | null>(null);
  const [fileHits, setFileHits] = useState<Suggestion[]>([]);
  const [highlight, setHighlight] = useState(0);
  const [tools, setTools] = useState<Suggestion[]>([]);
  const [agentList, setAgentList] = useState<{ project: string; agents: { name: string; type: string }[] } | null>(null);

  // @ autocomplete for agents: the project's custom agents (fetched once per project) plus the built-in roles.
  const wantsAgents = Boolean(token?.token.startsWith("@"));
  const projectKey = activeProject?.project_id ?? null;
  const customAgents = agentList && agentList.project === projectKey ? agentList.agents : null;
  useEffect(() => {
    if (!wantsAgents || !projectKey || customAgents !== null) return;
    api<{ agent_name: string; agent_type: string; status?: string; custom?: boolean }[]>(
      `/api/v1/projects/${projectKey}/agents`)
      .then((rows) => setAgentList({ project: projectKey, agents: rows
        .filter((a) => a.custom && (a.status ?? "ACTIVE") === "ACTIVE")
        .map((a) => ({ name: a.agent_name.trim().replace(/\s+/g, "-"), type: a.agent_type })) }))
      .catch(() => setAgentList({ project: projectKey, agents: [] }));
  }, [wantsAgents, projectKey, customAgents]);

  // # autocomplete: the tools the server actually offers (one request, on first use).
  const wantsTools = Boolean(token?.token.startsWith("#"));
  useEffect(() => {
    if (!wantsTools || tools.length > 0) return;
    api<{ tools: RegistryTool[] }>("/api/tools/registry")
      .then((found) => setTools(found.tools.map(toolSuggestion)))
      .catch(() => setTools([]));
  }, [wantsTools, tools.length]);

  // @ autocomplete: repository files and symbols from the project's code index.
  const fileQuery = token && token.token.startsWith("@") && !token.token.toLowerCase().startsWith("@agent")
    ? token.token.slice(1) : null;
  useEffect(() => {
    if (fileQuery === null || !activeProject) return;
    const handle = window.setTimeout(() => {
      api<{ files: string[]; symbols: { name: string; kind: string; path: string }[] }>(
        `/api/v1/projects/${activeProject.project_id}/files?q=${encodeURIComponent(fileQuery)}&limit=8`)
        .then((found) => setFileHits([
          ...found.files.map((path) => ({ label: `@${path}`, insert: `@${path} `, hint: "file" })),
          ...found.symbols.slice(0, 5).map((s) => ({ label: `@${s.path}`, insert: `@${s.path} `,
                                                      hint: `${s.kind.toLowerCase()} ${s.name}` })),
        ]))
        .catch(() => setFileHits([]));
    }, 150);
    return () => window.clearTimeout(handle);
  }, [fileQuery, activeProject]);

  const agents = token && token.token.startsWith("@") ? agentSuggestions(token.token, customAgents ?? []) : [];
  const suggestions: Suggestion[] = !token ? [] : token.token.startsWith("#")
    ? tools.filter((t) => t.label.toLowerCase().startsWith(token.token.toLowerCase())).slice(0, 8)
    : token.token.startsWith("/")
    ? COMMANDS.filter((c) => c.label.toLowerCase().startsWith(token.token.toLowerCase()))
    : token.token.toLowerCase().startsWith("@agent") ? agents.slice(0, 10)
    : fileQuery !== null ? [...agents.slice(0, token.token.length <= 1 ? 3 : 4), ...fileHits]
    : [];

  const pick = (choice: Suggestion) => {
    if (!token) return;
    const next = promptText.slice(0, token.start) + choice.insert + promptText.slice(token.start + token.token.length);
    onChangePrompt(next);
    setToken(null);
    setHighlight(0);
    window.setTimeout(() => input.current?.focus(), 0);
  };

  const handleChange = (event: ChangeEvent<HTMLTextAreaElement>) => {
    onChangePrompt(event.target.value);
    setToken(activeToken(event.target.value, event.target.selectionStart ?? event.target.value.length));
    setHighlight(0);
  };

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    void onSubmitPrompt();
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (suggestions.length > 0) {
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        setHighlight((h) => (h + (event.key === "ArrowDown" ? 1 : suggestions.length - 1)) % suggestions.length);
        return;
      }
      if (event.key === "Tab" || (event.key === "Enter" && !event.shiftKey)) {
        event.preventDefault();
        pick(suggestions[Math.min(highlight, suggestions.length - 1)]);
        return;
      }
      if (event.key === "Escape") { setToken(null); return; }
    }
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void onSubmitPrompt();
    }
  };

  const canSend = (promptText.trim().length > 0 || attachments.length > 0) && !submitting;

  return (
    <div className="composer-dock">
      <form className="composer-pill" onSubmit={handleSubmit}>
        {suggestions.length > 0 && (
          <ul className="composer-suggest" role="listbox" aria-label="Suggestions">
            {suggestions.map((s, i) => (
              <li key={`${s.label}-${i}`} role="option" aria-selected={i === highlight}
                  className={i === highlight ? "active" : ""}
                  onMouseDown={(e) => { e.preventDefault(); pick(s); }}>
                <code>{s.label}</code><span className="muted-text">{s.hint}</span>
              </li>
            ))}
          </ul>
        )}
        {attachments.length > 0 && (
          <div className="composer-attachments" aria-label="Attached files">
            {attachments.map((file, i) => (
              <span key={`${file.name}-${i}`} className="chip-btn attachment">
                📎 {file.name} <span className="muted-text">{Math.max(1, Math.round(file.size / 1024))} KB</span>
                <button type="button" aria-label={`Remove ${file.name}`} onClick={() => onRemoveAttachment(i)}>×</button>
              </span>
            ))}
          </div>
        )}
        <textarea
          ref={input}
          className="composer-input"
          rows={1}
          value={promptText}
          onChange={handleChange}
          onKeyDown={handleKeyDown}
          onBlur={() => window.setTimeout(() => setToken(null), 100)}
          placeholder={placeholder ?? (activeTask
            ? "Ask a question, describe follow-up work, @file to point at code, /help for commands..."
            : "Ask anything, or describe work to plan, build or fix. @file to point at code, /help for commands...")}
          aria-label="Copilot prompt input"
        />
        <div className="composer-footer">
          <div className="composer-chips">
            <button type="button" className="chip-btn" onClick={onOpenSettings}
                    title="Configure or switch workspace project">
              <PlusIcon size={13} />
              <span>{activeProject ? activeProject.name : "Add workspace"}</span>
            </button>
            <button type="button" className="chip-btn" onClick={() => fileInput.current?.click()}
                    title="Attach files (25 MB each, up to 20)">
              <span aria-hidden>📎</span><span>Attach</span>
            </button>
            <input ref={fileInput} type="file" multiple hidden accept={ACCEPT}
                   onChange={(e) => { onAttach(Array.from(e.target.files ?? [])); e.target.value = ""; }} />
            {activeTask && (
              <button type="button" className={`chip-btn${showToolRunner ? " active" : ""}`}
                      onClick={onToggleToolRunner}>
                <TerminalIcon size={13} />
                <span>Tools</span>
              </button>
            )}
            <button type="button" className="chip-btn" onClick={onToggleRoutingPolicy}
                    title="Toggle experimental routing policy">
              <span>Policy: {routingPolicy}</span>
            </button>
          </div>
          {submitting ? (
            <button type="button" className="send-btn ready stop-btn" onClick={() => void onStop()}
                    aria-label="Stop" title="Stop: abandon the model call now">
              <StopIcon />
            </button>
          ) : (
            <button type="submit" className={`send-btn${canSend ? " ready" : ""}`} disabled={!canSend}
                    aria-label="Send prompt" title="Send">
              <SendIcon />
            </button>
          )}
        </div>
      </form>
      <p className="composer-disclaimer">
        Questions get a chat reply; work requests get a spec you approve before any agent runs.
      </p>
    </div>
  );
}
