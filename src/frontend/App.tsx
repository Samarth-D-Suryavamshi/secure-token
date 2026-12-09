import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { newRun, wasStopped, type Run } from "./runs";
import { AuthGate, Session } from "./components/AuthGate";
import { Composer } from "./components/Composer";
import { ReauthDialog } from "./components/ReauthDialog";
import { ChatThread, type ChatMessage } from "./components/ChatThread";
import { AgentFeed } from "./components/AgentFeed";
import { CopilotStream } from "./components/CopilotStream";
import { RefreshIcon, SettingsIcon, SparkleIcon } from "./components/Icons";
import { Sidebar } from "./components/Sidebar";
import { TopBarDrawers } from "./components/TopBarDrawers";
import { AgentsPage } from "./pages/AgentsPage";
import { ConsoleProps } from "./pages/context";
import { GovernancePage } from "./pages/GovernancePage";
import { InsurancePage } from "./pages/InsurancePage";
import { OverviewPage } from "./pages/OverviewPage";
import { ProjectsPage } from "./pages/ProjectsPage";
import { FeedbackPage } from "./pages/FeedbackPage";
import { SecurityPage } from "./pages/SecurityPage";
import { TasksPage } from "./pages/TasksPage";
import { TeamPage } from "./pages/TeamPage";
import { UsagePage } from "./pages/UsagePage";
import { capabilities, consoleFor, View, viewsFor } from "./rbac";
import {
  ActiveDrawer,
  ClarificationQuestion,
  ContextReconstruction,
  Project,
  ProjectSnapshot,
  RequirementFinding,
  RequirementVersion,
  RoutingDecision,
  Task,
  ToolOperation,
} from "./types";

/** Console URLs: /p/<project_id>/<view>. The server's dashboard_route uses the same /p/<project_id>/ prefix. */
function readLocation(): { projectId: string; view: View | null } {
  const match = window.location.pathname.match(/^\/p\/([^/]+)(?:\/([a-z]+))?/);
  return { projectId: match?.[1] ?? "", view: (match?.[2] as View | undefined) ?? null };
}

type Theme = "light" | "dark";

function useTheme(): [Theme, () => void] {
  const [theme, setTheme] = useState<Theme>(() =>
    (window.localStorage?.getItem("st-theme") as Theme | null) ?? "light");
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    window.localStorage?.setItem("st-theme", theme);
  }, [theme]);
  return [theme, () => setTheme((current) => (current === "light" ? "dark" : "light"))];
}

export function App() {
  const [session, setSession] = useState<Session | null>(null);
  const [sessionChecked, setSessionChecked] = useState(false);

  useEffect(() => {
    let cancelled = false;
    api<Session>("/api/v1/me")
      .then((me) => { if (!cancelled) setSession(me); })
      .catch(() => { if (!cancelled) setSession(null); })
      .finally(() => { if (!cancelled) setSessionChecked(true); });
    const expired = () => setSession(null);
    window.addEventListener("st:unauthorized", expired);
    return () => { cancelled = true; window.removeEventListener("st:unauthorized", expired); };
  }, []);

  if (!sessionChecked) return null;
  if (!session) return <AuthGate onAuthenticated={setSession} />;
  return <Workspace session={session} onSessionChange={setSession} />;
}

function Workspace({ session, onSessionChange }: { session: Session; onSessionChange: (s: Session | null) => void }) {
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [drawer, setDrawer] = useState<ActiveDrawer>("none");
  const [requestedView, setRequestedView] = useState<View | null>(() => readLocation().view);
  const [theme, toggleTheme] = useTheme();

  const [projects, setProjects] = useState<Project[]>([]);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState<string>(() => readLocation().projectId);
  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(null);

  const [versions, setVersions] = useState<RequirementVersion[]>([]);
  const [findings, setFindings] = useState<RequirementFinding[]>([]);
  const [questions, setQuestions] = useState<ClarificationQuestion[]>([]);
  const [snapshots, setSnapshots] = useState<ProjectSnapshot[]>([]);
  const [reconstruction, setReconstruction] = useState<ContextReconstruction | null>(null);
  const [toolOperations, setToolOperations] = useState<ToolOperation[]>([]);

  const [routingPolicy, setRoutingPolicy] = useState<"fixed" | "cost_transfer">("fixed");
  const [executionClass, setExecutionClass] = useState<"CENTRAL" | "LOCAL">("CENTRAL");
  const [routingDecision, setRoutingDecision] = useState<RoutingDecision | null>(null);

  const [promptText, setPromptText] = useState("");
  const [attachments, setAttachments] = useState<File[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [analysisError, setAnalysisError] = useState<string | null>(null);
  const [chatLog, setChatLog] = useState<ChatMessage[]>([]);
  const [chatWaiting, setChatWaiting] = useState(false);
  const runRef = useRef<Run | null>(null);
  const [feedPoke, setFeedPoke] = useState(0);
  const [showToolRunner, setShowToolRunner] = useState(false);
  const [banner, setBanner] = useState<{ text: string; isError: boolean } | null>(null);

  const notify = useCallback((text: string, isError = false) => {
    setBanner({ text, isError });
  }, []);

  const refreshAll = useCallback(async () => {
    try {
      const [projectList, taskList] = await Promise.all([
        api<Project[]>("/api/projects"),
        api<Task[]>("/api/tasks"),
      ]);
      onSessionChange(await api<Session>("/api/v1/me"));
      const uniqueProjects = projectList.filter(
        (project, index, self) =>
          index === self.findIndex((p) => p.project_id === project.project_id),
      );
      setProjects(uniqueProjects);
      setTasks(taskList);
      setSelectedProjectId((current) => {
        if (current && uniqueProjects.some((p) => p.project_id === current)) return current;
        const ordered = [...uniqueProjects].sort(
          (a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime(),
        );
        return ordered[0]?.project_id || "";
      });
    } catch (err) {
      notify(err instanceof Error ? err.message : "Unable to load workspace data", true);
    }
  }, [notify, onSessionChange]);

  // A signed-in user opening an invitation link joins the project without signing out.
  useEffect(() => {
    const token = new URLSearchParams(window.location.search).get("invitation");
    if (!token) return;
    window.history.replaceState(null, "", window.location.pathname);
    api("/api/v1/auth/invitations/accept", { method: "POST", body: JSON.stringify({ token }) })
      .then(async () => { notify("Invitation accepted: you joined the project."); await refreshAll(); })
      .catch((err) => notify(`Invitation not accepted: ${err instanceof Error ? err.message : "unknown error"}`, true));
  }, [notify, refreshAll]);

  const loadTaskData = useCallback(
    async (taskId: string, userId: string) => {
      try {
        const [reqVersions, taskSnapshots, contextRec, toolOps] = await Promise.all([
          api<RequirementVersion[]>(`/api/tasks/${taskId}/requirement-versions`).catch(() => []),
          api<ProjectSnapshot[]>(`/api/tasks/${taskId}/snapshots`).catch(() => []),
          api<ContextReconstruction>(`/api/tasks/${taskId}/context-reconstruction`).catch(() => null),
          api<ToolOperation[]>(`/api/tasks/${taskId}/tool-operations?user_id=${encodeURIComponent(userId)}`).catch(
            () => [],
          ),
        ]);
        setVersions(reqVersions);
        setSnapshots(taskSnapshots);
        setReconstruction(contextRec);
        setToolOperations(toolOps);

        const latest = reqVersions[reqVersions.length - 1];
        if (latest) {
          const [verFindings, verQuestions] = await Promise.all([
            api<RequirementFinding[]>(`/api/requirements/${latest.requirement_version_id}/findings`).catch(() => []),
            api<ClarificationQuestion[]>(`/api/requirements/${latest.requirement_version_id}/questions`).catch(
              () => [],
            ),
          ]);
          setFindings(verFindings);
          setQuestions(verQuestions);
        } else {
          setFindings([]);
          setQuestions([]);
        }
      } catch (err) {
        notify(err instanceof Error ? err.message : "Unable to load task details", true);
      }
    },
    [notify],
  );

  const decideRoute = useCallback(
    async (policy: "fixed" | "cost_transfer", execClass: "CENTRAL" | "LOCAL") => {
      try {
        const decision = await api<RoutingDecision>("/api/routing/decide", {
          method: "POST",
          body: JSON.stringify({
            policy,
            execution_class: execClass,
            task_features: { prefer_local: execClass === "LOCAL" },
          }),
        });
        setRoutingDecision(decision);
        return decision;
      } catch (err) {
        notify(err instanceof Error ? err.message : "Routing decision failed", true);
        return null;
      }
    },
    [notify],
  );

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void refreshAll();
      void decideRoute("fixed", "CENTRAL");
    }, 0);
    return () => window.clearTimeout(timer);
  }, [refreshAll, decideRoute]);

  const activeTask = tasks.find((t) => t.task_id === selectedTaskId) || null;
  const activeProject =
    projects.find((p) => p.project_id === (activeTask?.project_id || selectedProjectId)) || null;
  const activeRole = session.projects.find((p) => p.project_id === activeProject?.project_id)?.role ?? null;
  const roleConsole = consoleFor(activeRole);
  const can = capabilities(activeRole);
  // A role only reaches its own views; anything else (a stale URL, a project switch) lands on the role's home.
  const view: View = requestedView && viewsFor(activeRole).includes(requestedView) ? requestedView : roleConsole.home;

  useEffect(() => {
    const path = activeProject ? `/p/${activeProject.project_id}/${view}` : "/";
    if (window.location.pathname !== path) window.history.replaceState(null, "", path);
  }, [activeProject, view]);

  const selectProject = useCallback((projectId: string) => {
    setSelectedProjectId(projectId);
    setSelectedTaskId(null);
    setRequestedView(null);
  }, []);

  const handleSelectTask = useCallback((taskId: string | null) => {
    setSelectedTaskId(taskId);
    if (!taskId) setChatLog([]);
    if (!taskId) {
      setVersions([]);
      setFindings([]);
      setQuestions([]);
      setSnapshots([]);
      setReconstruction(null);
      setToolOperations([]);
    }
  }, []);

  useEffect(() => {
    if (!activeTask) return;
    const timer = window.setTimeout(() => {
      void loadTaskData(activeTask.task_id, activeTask.user_id);
    }, 0);
    return () => window.clearTimeout(timer);
  }, [activeTask, loadTaskData]);

  const say = (text: string, userText?: string) => setChatLog((log) => [
    ...log, ...(userText ? [{ id: `u-${Date.now()}`, role: "user" as const, text: userText }] : []),
    { id: `s-${Date.now()}`, role: "assistant" as const, text, model: "Secure Token" }]);

  /** /help, /tool and @agent:ROLE run without going through intake. Returns true when handled. */
  const runCommand = async (text: string): Promise<boolean> => {
    if (text === "/help") {
      say(["**What you can type**", "- A question (\"how does checkout work?\", \"what's the progress?\") gets a chat reply.",
           "- Work (\"fix the TypeError in cart.py\", \"add CSV export\") becomes a task with a spec to approve.",
           "- `@path/to/file.py` points the task at that file (agents start there).",
           "- `/tool <name> {json}` runs one tool on the active task, e.g. `/tool read_file {\"path\": \"README.md\"}`.",
           "- `@agent:REVIEWER <instruction>` asks one agent role to do one thing on the active task "
           + "(roles: CONTEXT_CURATOR, REVIEWER, TESTER, IMPLEMENTER, PLANNER, DOC_GENERATOR).",
           "- 📎 Attach adds files (text, code, PDF, DOCX, images, ZIP; 25 MB each)."].join("\n"), text);
      return true;
    }
    const tool = /^\/tool\s+(\w+)\s*(\{[\s\S]*\})?$/.exec(text);
    if (tool) {
      if (!activeTask) { notify("Select a task first: tools run on the active task.", true); return true; }
      const result = await api<{ status: string; output?: string }>("/api/tools/execute", {
        method: "POST", body: JSON.stringify({ task_id: activeTask.task_id, user_id: session.account.user_id,
                                               tool_name: tool[1], arguments: tool[2] ? JSON.parse(tool[2]) : {} }) });
      say(`\`${tool[1]}\` → **${result.status}**\n\n\`\`\`\n${String(result.output ?? "").slice(0, 4000)}\n\`\`\``, text);
      if (activeTask) await loadTaskData(activeTask.task_id, activeTask.user_id);
      return true;
    }
    const agent = /^@agent:([A-Z_]+)\s+([\s\S]+)$/.exec(text);
    if (agent) {
      if (!activeTask) { notify("Select a task first: agents work on the active task.", true); return true; }
      const run = await api<{ role: string; write_paths: string[] }>(`/api/v1/tasks/${activeTask.task_id}/agent-runs`, {
        method: "POST", body: JSON.stringify({ role: agent[1], instruction: agent[2] }) });
      setFeedPoke((n) => n + 1);
      say(`Asked the **${run.role}** agent. Follow it in the activity panel above.`
          + (run.write_paths.length ? ` It may change: ${run.write_paths.join(", ")}.` : " It is read-only."), text);
      return true;
    }
    return false;
  };

  const handleSubmitPrompt = async () => {
    const text = promptText.trim();
    if ((!text && attachments.length === 0) || submitting) return;
    if (text.startsWith("/") || text.startsWith("@agent:")) {
      setSubmitting(true);
      try {
        if (await runCommand(text)) { setPromptText(""); return; }
      } catch (err) {
        const message = err instanceof Error ? err.message : "Command failed";
        say(`**Could not run that.** ${message}`
            + (message.includes("SNAPSHOT_NOT_APPROVED") || message.includes("approved")
              ? "\n\nAgents work only after the spec and the PRE snapshot are approved (Approvals page)." : "")
            + (message.includes("tag the files") ? "\n\nType `@` and pick the files the implementer may change." : ""),
            text);
        setPromptText("");
        return;
      } finally {
        setSubmitting(false);
      }
    }
    const taggedFiles = Array.from(text.matchAll(/(?:^|\s)@([\w./-]+\.\w+)/g), (m) => m[1]);
    if (activeProject && attachments.length === 0 && taggedFiles.length === 0) {
      // Casual messages and questions get a chat reply; only work requests become tasks with specs.
      const userMessage: ChatMessage = { id: `u-${Date.now()}`, role: "user", text };
      setSubmitting(true);
      setChatWaiting(true);
      const run = newRun();
      runRef.current = run;
      try {
        const answer = await api<{ mode: "chat" | "task"; reply?: string; model?: string | null;
                                   model_call_id?: string | null }>(
          `/api/v1/projects/${activeProject.project_id}/conversation`,
          { method: "POST", body: JSON.stringify({ message: text, task_id: selectedTaskId }), ...run.init });
        if (answer.mode === "chat") {
          setPromptText("");
          setChatLog((log) => [...log, userMessage,
            { id: `a-${Date.now()}`, role: "assistant", text: answer.reply ?? "", model: answer.model,
              modelCallId: answer.model_call_id ?? null, taskId: selectedTaskId || null }]);
          return;
        }
      } catch (err) {
        if (wasStopped(err)) {
          setPromptText("");
          setChatLog((log) => [...log, userMessage,
            { id: `s-${Date.now()}`, role: "assistant", text: "_Stopped. Nothing was saved._", model: "Secure Token" }]);
          return;
        }
        // otherwise fall through: treat it as a task request
      } finally {
        runRef.current = null;
        setChatWaiting(false);
        setSubmitting(false);
      }
    }
    setSubmitting(true);
    setAnalyzing(true);
    setAnalysisError(null);
    const run = newRun();
    runRef.current = run;
    try {
      let targetProject = activeProject;
      if (!targetProject) {
        const created = await api<{ project_id: string }>("/api/v1/projects", {
          method: "POST",
          body: JSON.stringify({ name: "My workspace" }),
        });
        await refreshAll();
        targetProject = { project_id: created.project_id } as Project;
      }
      const created = await api<Task>("/api/tasks", {
        method: "POST",
        body: JSON.stringify({
          project_id: targetProject.project_id,
          user_id: session.account.user_id,
          raw_request: text || `Review the attached files: ${attachments.map((f) => f.name).join(", ")}`,
        }),
      });
      setPromptText("");
      setSelectedTaskId(created.task_id);
      if (taggedFiles.length) {
        await api(`/api/v1/tasks/${created.task_id}/inputs/tagged`, {
          method: "POST", body: JSON.stringify({ paths: taggedFiles }) });
      }
      if (attachments.length) {
        const form = new FormData();
        attachments.forEach((file) => form.append("files", file));
        const stored = await api<{ file_name: string; status: string; rejection_reason: string | null }[]>(
          `/api/v1/tasks/${created.task_id}/inputs`, { method: "POST", body: form });
        setAttachments([]);
        const rejected = stored.filter((f) => f.status === "REJECTED");
        if (rejected.length) notify(rejected.map((f) => `${f.file_name}: ${f.rejection_reason}`).join("; "), true);
      }
      const analysis = await api<{ executable: boolean; kind: string; markdown: string }>(
        `/api/tasks/${created.task_id}/analyze-review?allow_no_repo=true`, { method: "POST", ...run.init });
      await refreshAll();
      await loadTaskData(created.task_id, created.user_id);
      if (!analysis.executable) {
        // RESEARCH / QUESTION: the answer is the result; nothing to approve.
        setChatLog((log) => [...log, { id: `${created.task_id}-answer`, role: "assistant", text: analysis.markdown,
                                       model: analysis.kind, taskId: created.task_id }]);
        notify("Answered: nothing to approve or execute for this request.");
      } else {
        notify(`${analysis.kind} request analyzed: the spec is ready for review`);
      }
    } catch (err) {
      if (wasStopped(err)) {
        notify("Stopped. The task is kept; open it and choose Analyze again when you are ready.");
      } else {
        const msg = err instanceof Error ? err.message : "Repository analysis or model review failed";
        setAnalysisError(msg);
        notify(msg, true);
      }
      await refreshAll();
    } finally {
      runRef.current = null;
      setSubmitting(false);
      setAnalyzing(false);
    }
  };

  /** Stop button: abandons the model call this screen is waiting on, and stops the active task's agents. */
  const stopWork = async () => {
    const run = runRef.current;
    if (run) await run.stop();
    if (!run && activeTask) {
      try {
        const result = await api<{ stopped_steps: string[]; stopped_requests: number }>(
          `/api/v1/tasks/${activeTask.task_id}/stop`, { method: "POST" });
        const count = result.stopped_steps.length + result.stopped_requests;
        notify(count ? `Stopping ${count} running step${count === 1 ? "" : "s"}.` : "Nothing is running on this task.");
        await loadTaskData(activeTask.task_id, activeTask.user_id);
      } catch (err) {
        notify(err instanceof Error ? err.message : "Could not stop the task", true);
      }
    }
  };

  const signOut = async () => {
    try {
      await api("/api/v1/auth/logout", { method: "POST" });
    } finally {
      onSessionChange(null);
    }
  };

  const toggleRoutingPolicy = () => {
    const next = routingPolicy === "fixed" ? "cost_transfer" : "fixed";
    setRoutingPolicy(next);
    void decideRoute(next, executionClass);
  };

  return (
    <div className="gemini-shell">
      <Sidebar
        collapsed={sidebarCollapsed}
        onToggleCollapse={() => setSidebarCollapsed((prev) => !prev)}
        console={roleConsole}
        projects={projects}
        projectRoles={Object.fromEntries(session.projects.map((p) => [p.project_id, p.role]))}
        selectedProjectId={activeProject?.project_id ?? selectedProjectId}
        onSelectProject={selectProject}
        view={view}
        onSelectView={setRequestedView}
        tasks={view === "workspace" && can.createTask
          ? tasks.filter((t) => t.project_id === activeProject?.project_id)
          : null}
        selectedTaskId={selectedTaskId}
        onSelectTask={handleSelectTask}
        canCreateTask={can.createTask}
      />

      <div className="gemini-main">
        <header className="gemini-topbar">
          <div className="topbar-brand">
            <SparkleIcon size={20} />
            <span className="brand-title">Secure Token</span>
            {activeProject && <span className="brand-pill">{activeProject.name}</span>}
            {activeProject && <span className="badge accent">{activeRole ?? "NO ACCESS"}</span>}
          </div>

          <div className="topbar-actions">
            {routingDecision && (
              <button
                type="button"
                className="route-chip"
                onClick={toggleRoutingPolicy}
                title="Switch routing policy"
              >
                <span>{routingDecision.provider_id}</span>
                <span>·</span>
                <span>{routingDecision.model_id}</span>
              </button>
            )}

            <button type="button" className="btn-secondary" onClick={toggleTheme}
                    aria-label="Toggle color theme" title="Toggle color theme">
              {theme === "light" ? "Dark" : "Light"}
            </button>

            <button
              type="button"
              className="icon-btn"
              onClick={() => void refreshAll()}
              title="Refresh"
              aria-label="Refresh workspace"
            >
              <RefreshIcon />
            </button>

            <button
              type="button"
              className={`icon-btn${drawer === "settings" ? " active" : ""}`}
              onClick={() => setDrawer((prev) => (prev === "settings" ? "none" : "settings"))}
              title="Settings"
              aria-label="Settings"
            >
              <SettingsIcon />
            </button>
          </div>
        </header>

        {banner && (
          <div className={`status-banner ${banner.isError ? "error" : "info"}`} role="alert">
            <span>{banner.text}</span>
            <button type="button" className="collapse-toggle" onClick={() => setBanner(null)}>
              Dismiss
            </button>
          </div>
        )}

        {view === "workspace" ? (
          <>
            <main className="copilot-scroll">
              {(activeTask || chatLog.length === 0) && <CopilotStream
                activeProject={activeProject}
                activeTask={activeTask}
                analyzing={analyzing}
                analysisError={analysisError}
                versions={versions}
                findings={findings}
                questions={questions}
                snapshots={snapshots}
                reconstruction={reconstruction}
                toolOperations={toolOperations}
                routingDecision={routingDecision}
                taskChatResponse={null}
                showToolRunner={showToolRunner}
                onToggleToolRunner={() => setShowToolRunner((prev) => !prev)}
                onPromptSuggestion={(text) => setPromptText(text)}
                onOpenSettings={() => setDrawer("settings")}
                onRefreshTaskData={loadTaskData}
                onRefreshAll={refreshAll}
                onNotify={notify}
              />}
              {activeTask && <AgentFeed key={activeTask.task_id} taskId={activeTask.task_id} refreshKey={feedPoke}
                                          projectId={activeTask.project_id} />}
              <ChatThread messages={activeTask ? chatLog.slice(-6) : chatLog} waiting={chatWaiting}
                          projectId={activeProject?.project_id ?? null} />
            </main>

            {activeProject && !can.createTask ? (
              <div className="composer-dock">
                <p className="composer-disclaimer" role="note">
                  {activeRole === "VIEWER" ? "Read-only role: you can follow tasks, governance and usage, but not start tasks."
                    : "You are not a member of this project."}
                </p>
              </div>
            ) : (
            <Composer
              promptText={promptText}
              onChangePrompt={setPromptText}
              onSubmitPrompt={handleSubmitPrompt}
              activeProject={activeProject}
              activeTask={activeTask}
              routingPolicy={routingPolicy}
              showToolRunner={showToolRunner}
              onToggleToolRunner={() => setShowToolRunner((prev) => !prev)}
              onToggleRoutingPolicy={toggleRoutingPolicy}
              onOpenSettings={() => setDrawer("settings")}
              submitting={submitting}
              onStop={stopWork}
              attachments={attachments}
              onAttach={(files) => setAttachments((current) => [...current, ...files].slice(0, 20))}
              onRemoveAttachment={(index) => setAttachments((current) => current.filter((_, i) => i !== index))}
            />
            )}
          </>
        ) : (
          <main className="copilot-scroll">
            {view === "projects" ? (
              <ProjectsPage session={session} role={activeRole} projects={projects}
                            selectedProjectId={activeProject?.project_id ?? ""}
                            onSelectProject={selectProject} onRefresh={refreshAll} onNotify={notify} />
            ) : (
              <ConsoleView view={view} props={{
                session, role: activeRole, activeProject, tasks, activeTask,
                onSelectTask: handleSelectTask, onNavigate: setRequestedView, onNotify: notify,
              }} />
            )}
          </main>
        )}
      </div>

      <ReauthDialog totpEnabled={session.account.totp_enabled} />
      <TopBarDrawers
        drawer={drawer}
        onClose={() => setDrawer("none")}
        session={session}
        onSignOut={signOut}
        routingPolicy={routingPolicy}
        executionClass={executionClass}
        onChangeRoutingConfig={(policy, execClass) => {
          setRoutingPolicy(policy);
          setExecutionClass(execClass);
          void decideRoute(policy, execClass);
        }}
        onDecideRoute={decideRoute}
        onRefresh={refreshAll}
        onNotify={notify}
      />
    </div>
  );
}

function ConsoleView({ view, props }: { view: Exclude<View, "workspace" | "projects">; props: ConsoleProps }) {
  switch (view) {
    case "overview": return <OverviewPage {...props} />;
    case "tasks": return <TasksPage {...props} />;
    case "approvals": return <GovernancePage {...props} />;
    case "team": return <TeamPage {...props} />;
    case "agents": return <AgentsPage {...props} />;
    case "usage": return <UsagePage {...props} />;
    case "security": return <SecurityPage {...props} />;
    case "feedback": return <FeedbackPage {...props} />;
    case "insurance": return <InsurancePage {...props} />;
  }
}
