import React, { FormEvent, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";

type Project = { project_id: string; name: string; repository_path: string; is_authorized: boolean };
type Task = { task_id: string; raw_request: string; state: string; final_outcome: string | null };

const api = async (path: string, options?: RequestInit) => {
  const response = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", ...options?.headers },
  });
  if (!response.ok) throw new Error(await response.text());
  return response.json();
};

function App() {
  const [tab, setTab] = useState("workspace");
  const [projects, setProjects] = useState<Project[]>([]);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [message, setMessage] = useState("");

  const refresh = async () => {
    try {
      setProjects(await api("/api/projects"));
      setTasks(await api("/api/tasks"));
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Unable to load data");
    }
  };

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void refresh();
    }, 0);
    return () => window.clearTimeout(timer);
  }, []);

  return (
    <main>
      <aside>
        <h1>Secure Token</h1>
        {["workspace", "tasks", "requirements", "routing", "execution", "evaluation", "claims", "settings"].map((item) => (
          <button className={tab === item ? "active" : ""} key={item} onClick={() => setTab(item)}>
            {item[0].toUpperCase() + item.slice(1)}
          </button>
        ))}
      </aside>
      <section>
        <header>
          <span>ST v2.0</span>
          <button onClick={() => void refresh()}>Refresh</button>
        </header>
        {message && <div className="error" role="alert">{message}</div>}
        {tab === "workspace" && <Workspace projects={projects} tasks={tasks} onChange={refresh} setMessage={setMessage} />}
        {tab === "tasks" && <TaskPanel tasks={tasks} onChange={refresh} setMessage={setMessage} />}
        {tab === "requirements" && <RequirementPanel setMessage={setMessage} />}
        {tab === "routing" && <RoutingPanel setMessage={setMessage} />}
        {tab === "execution" && <StatePanel tasks={tasks} />}
        {tab === "evaluation" && <EvaluationPanel setMessage={setMessage} />}
        {tab === "claims" && <ClaimsPanel setMessage={setMessage} />}
        {tab === "settings" && <SettingsPanel />}
      </section>
    </main>
  );
}

function Workspace({ projects, tasks, onChange, setMessage }: PanelProps & { projects: Project[]; tasks: Task[] }) {
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    try {
      const user = await api("/api/users?display_name=Local%20User", { method: "POST" });
      await api("/api/projects", {
        method: "POST",
        body: JSON.stringify({
          owner_user_id: user.user_id,
          name: form.get("name"),
          repository_path: form.get("path"),
          is_authorized: form.get("authorized") === "on",
        }),
      });
      setMessage("Project registered");
      await onChange?.();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Project registration failed");
    }
  };
  return (
    <div className="panel">
      <h2>Project workspace</h2>
      <p>{projects.length} authorized projects · {tasks.length} tasks</p>
      <form onSubmit={submit}>
        <input name="name" placeholder="Project name" required />
        <input name="path" placeholder="Absolute repository path" required />
        <label><input name="authorized" type="checkbox" /> Authorize workspace access</label>
        <button>Register project</button>
      </form>
      <div className="cards">
        {projects.map((project) => (
          <article key={project.project_id}>
            <h3>{project.name}</h3>
            <code>{project.repository_path}</code>
            <span className={project.is_authorized ? "ok" : "warning"}>{project.is_authorized ? "Authorized" : "Not authorized"}</span>
          </article>
        ))}
      </div>
    </div>
  );
}

type PanelProps = {
  onChange?: () => Promise<void>;
  setMessage: (message: string) => void;
};

function TaskPanel({ tasks, onChange, setMessage }: PanelProps & { tasks: Task[] }) {
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    try {
      await api("/api/tasks", {
        method: "POST",
        body: JSON.stringify({
          project_id: form.get("project"),
          user_id: form.get("user"),
          raw_request: form.get("request"),
        }),
      });
      setMessage("Task created");
      await onChange?.();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Task creation failed");
    }
  };
  return (
    <div className="panel">
      <h2>Tasks</h2>
      <form onSubmit={submit}>
        <input name="project" placeholder="Project ID" required />
        <input name="user" placeholder="User ID" required />
        <textarea name="request" placeholder="Raw task request" required />
        <button>Create task</button>
      </form>
      {tasks.map((task) => (
        <article key={task.task_id}><code>{task.task_id}</code><p>{task.raw_request}</p><b>{task.state}</b></article>
      ))}
    </div>
  );
}

function RequirementPanel({ setMessage }: { setMessage: (message: string) => void }) {
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    try {
      await api(`/api/tasks/${form.get("task")}/requirements`, {
        method: "POST",
        body: JSON.stringify({
          title: form.get("title"),
          description: form.get("description"),
          readiness_state: "R2",
          formal_spec_json: {},
          assumptions_json: [],
          acceptance_criteria: [{ criterion_code: "AC-01", description: "Tests pass", criticality: "MANDATORY" }],
        }),
      });
      setMessage("R2 requirement draft created");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Requirement creation failed");
    }
  };
  return (
    <div className="panel">
      <h2>Requirement analysis</h2>
      <form onSubmit={submit}>
        <input name="task" placeholder="Task ID" required />
        <input name="title" placeholder="Requirement title" required />
        <textarea name="description" placeholder="Approved behavior" required />
        <button>Create R2 draft</button>
      </form>
      <p>Execution remains blocked until an immutable R2 version is explicitly approved.</p>
    </div>
  );
}

function RoutingPanel({ setMessage }: { setMessage: (message: string) => void }) {
  const decide = async () => {
    try {
      const route = await api("/api/routing/decide", {
        method: "POST",
        body: JSON.stringify({ policy: "fixed", task_features: {}, execution_class: "CENTRAL" }),
      });
      setMessage(`${route.provider_id} / ${route.model_id}`);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Routing failed");
    }
  };
  return <div className="panel"><h2>Model routing</h2><button onClick={() => void decide()}>Choose provider-neutral route</button><p>Experimental routing values remain configurable and are not scientifically validated.</p></div>;
}

function StatePanel({ tasks }: { tasks: Task[] }) {
  return <div className="panel"><h2>Execution monitoring</h2>{tasks.map((task) => <article key={task.task_id}><b>{task.state}</b><code>{task.task_id}</code></article>)}</div>;
}

function EvaluationPanel({ setMessage }: { setMessage: (message: string) => void }) {
  return <div className="panel"><h2>Evaluation</h2><p>Submit criterion evidence from the API before a final outcome can pass.</p><button onClick={() => setMessage("No fabricated evaluation result; provide real evidence.")}>Check evidence gate</button></div>;
}

function ClaimsPanel({ setMessage }: { setMessage: (message: string) => void }) {
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    try {
      await api("/api/claims", { method: "POST", body: JSON.stringify({ user_id: form.get("user"), task_id: form.get("task"), idempotency_key: form.get("key"), evidence_hash: form.get("evidence") }) });
      setMessage("Simulated claim submitted");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Claim submission failed");
    }
  };
  return <div className="panel"><h2>Simulated Insurance Pool</h2><form onSubmit={submit}><input name="user" placeholder="User ID" required /><input name="task" placeholder="Task ID" required /><input name="key" placeholder="Idempotency key" required /><input name="evidence" placeholder="64-character Core evidence hash" minLength={64} maxLength={64} required /><button>Submit mock claim</button></form><p>This subsystem cannot settle real funds or mutate Core outcomes.</p></div>;
}

function SettingsPanel() {
  return <div className="panel"><h2>Settings</h2><p>Configure provider credentials only through environment variables.</p><code>DATABASE_URL · SANDBOX_TIMEOUT_SECONDS · CORRECTION_BUDGET_TOTAL</code></div>;
}

createRoot(document.getElementById("root")!).render(<React.StrictMode><App /></React.StrictMode>);
