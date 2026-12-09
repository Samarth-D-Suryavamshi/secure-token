import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import { AuthGate, Session } from "./components/AuthGate";
import { Composer } from "./components/Composer";
import { ReauthDialog } from "./components/ReauthDialog";
import { CopilotStream } from "./components/CopilotStream";
import { RefreshIcon, SettingsIcon, SparkleIcon } from "./components/Icons";
import { Sidebar } from "./components/Sidebar";
import { TopBarDrawers } from "./components/TopBarDrawers";
import { GovernancePage } from "./pages/GovernancePage";
import { InsurancePage } from "./pages/InsurancePage";
import { ProjectsPage } from "./pages/ProjectsPage";
import { TeamPage } from "./pages/TeamPage";
import { capabilities, Page, pagesFor } from "./rbac";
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
  const [page, setPage] = useState<Page>("workspace");

  const [projects, setProjects] = useState<Project[]>([]);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState<string>("");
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
  const [submitting, setSubmitting] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [analysisError, setAnalysisError] = useState<string | null>(null);
  const [taskChatResponse, setTaskChatResponse] = useState<{ response: string; model: string } | null>(null);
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

  const handleSelectTask = useCallback((taskId: string | null) => {
    setSelectedTaskId(taskId);
    setTaskChatResponse(null);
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

  const handleSubmitPrompt = async () => {
    const text = promptText.trim();
    if (!text) return;
    setSubmitting(true);
    setAnalyzing(true);
    setAnalysisError(null);
    try {
      let targetProject = activeProject;
      if (!targetProject) {
        targetProject = await api<Project>("/api/projects", {
          method: "POST",
          body: JSON.stringify({
            owner_user_id: session.account.user_id,
            name: "General Workspace",
            repository_path: ".",
            is_authorized: true,
          }),
        });
      }
      const created = await api<Task>("/api/tasks", {
        method: "POST",
        body: JSON.stringify({
          project_id: targetProject.project_id,
          user_id: session.account.user_id,
          raw_request: text,
        }),
      });
      setPromptText("");
      setSelectedTaskId(created.task_id);
      await api(`/api/tasks/${created.task_id}/analyze-review?allow_no_repo=true`, { method: "POST" });
      await refreshAll();
      await loadTaskData(created.task_id, created.user_id);
      try {
        const chat = await api<{ response: string; model: string }>(`/api/tasks/${created.task_id}/chat-response`, {
          method: "POST",
        });
        setTaskChatResponse(chat);
      } catch {
        setTaskChatResponse(null);
      }
      notify("Repository analyzed and Qwen review v1.0 generated");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Repository analysis or Qwen review failed";
      setAnalysisError(msg);
      notify(msg, true);
      await refreshAll();
    } finally {
      setSubmitting(false);
      setAnalyzing(false);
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
        projects={projects}
        selectedProjectId={selectedProjectId}
        onSelectProject={setSelectedProjectId}
        tasks={tasks}
        selectedTaskId={selectedTaskId}
        onSelectTask={handleSelectTask}
        pages={pagesFor(activeRole)}
        page={page}
        onSelectPage={setPage}
      />

      <div className="gemini-main">
        <header className="gemini-topbar">
          <div className="topbar-brand">
            <SparkleIcon size={20} />
            <span className="brand-title">Secure Token</span>
            {activeProject && <span className="brand-pill">{activeProject.name}</span>}
            {activeProject && (
              <span className="badge accent">
                {session.projects.find((p) => p.project_id === activeProject.project_id)?.role ?? "NO ACCESS"}
              </span>
            )}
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

        {page === "workspace" ? (
          <>
            <main className="copilot-scroll">
              <CopilotStream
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
                taskChatResponse={taskChatResponse}
                showToolRunner={showToolRunner}
                onToggleToolRunner={() => setShowToolRunner((prev) => !prev)}
                onPromptSuggestion={(text) => setPromptText(text)}
                onOpenSettings={() => setDrawer("settings")}
                onRefreshTaskData={loadTaskData}
                onRefreshAll={refreshAll}
                onNotify={notify}
              />
            </main>

            {activeProject && !capabilities(activeRole).createTask ? (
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
            />
            )}
          </>
        ) : (
          <main className="copilot-scroll">
            {page === "projects" && (
              <ProjectsPage session={session} projects={projects} selectedProjectId={selectedProjectId}
                            onSelectProject={setSelectedProjectId} onRefresh={refreshAll} onNotify={notify} />
            )}
            {page === "team" && <TeamPage session={session} activeProject={activeProject} onNotify={notify} />}
            {page === "governance" && (
              <GovernancePage session={session} activeProject={activeProject} activeTask={activeTask} onNotify={notify} />
            )}
            {page === "insurance" && (
              <InsurancePage session={session} activeProject={activeProject} activeTask={activeTask} onNotify={notify} />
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
