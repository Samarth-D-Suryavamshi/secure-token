import { Page, PAGE_LABELS } from "../rbac";
import { Project, Task } from "../types";
import { MenuIcon, PlusIcon } from "./Icons";

type SidebarProps = {
  collapsed: boolean;
  onToggleCollapse: () => void;
  projects: Project[];
  selectedProjectId: string;
  onSelectProject: (projectId: string) => void;
  tasks: Task[];
  selectedTaskId: string | null;
  onSelectTask: (taskId: string | null) => void;
  pages: Page[];
  page: Page;
  onSelectPage: (page: Page) => void;
};

export function Sidebar({
  collapsed,
  onToggleCollapse,
  projects,
  selectedProjectId,
  onSelectProject,
  tasks,
  selectedTaskId,
  onSelectTask,
  pages,
  page,
  onSelectPage,
}: SidebarProps) {
  const filteredTasks = selectedProjectId
    ? tasks.filter((task) => task.project_id === selectedProjectId)
    : tasks;

  return (
    <aside className={`gemini-sidebar${collapsed ? " collapsed" : ""}`} aria-label="Copilot navigation">
      <div className="sidebar-top">
        <button
          type="button"
          className="icon-btn"
          onClick={onToggleCollapse}
          title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
        >
          <MenuIcon />
        </button>
      </div>

      <button
        type="button"
        className="new-chat-btn"
        onClick={() => onSelectTask(null)}
        title="New task"
      >
        <PlusIcon />
        {!collapsed && <span>New task</span>}
      </button>

      {!collapsed && (
        <>
          <div className="sidebar-section-label">Pages</div>
          <nav className="sidebar-history" aria-label="Pages">
            {pages.map((item) => (
              <button
                type="button"
                key={item}
                className={`history-item${page === item ? " active" : ""}`}
                aria-current={page === item ? "page" : undefined}
                onClick={() => onSelectPage(item)}
              >
                <span className="history-title">{PAGE_LABELS[item]}</span>
              </button>
            ))}
          </nav>

          <div className="sidebar-section-label">Workspace</div>
          <select
            className="sidebar-project-select"
            aria-label="Active workspace project"
            value={selectedProjectId}
            onChange={(event) => onSelectProject(event.target.value)}
          >
            <option value="">
              {projects.length === 0 ? "No project registered" : "All projects"}
            </option>
            {projects.map((project) => (
              <option key={project.project_id} value={project.project_id}>
                {project.name} {project.is_authorized ? "· Authorized" : "· Unauthorized"}
              </option>
            ))}
          </select>

          <div className="sidebar-section-label">Recent tasks</div>
          <div className="sidebar-history">
            {filteredTasks.length === 0 ? (
              <p className="muted-text" style={{ padding: "6px 10px" }}>
                No tasks yet. Describe a task below to start.
              </p>
            ) : (
              filteredTasks.map((task) => (
                <button
                  type="button"
                  key={task.task_id}
                  className={`history-item${selectedTaskId === task.task_id ? " active" : ""}`}
                  onClick={() => onSelectTask(task.task_id)}
                >
                  <span className="history-title">{task.raw_request}</span>
                  <span className="history-meta">
                    <span>{task.state}</span>
                    <span>{task.task_id.slice(0, 8)}</span>
                  </span>
                </button>
              ))
            )}
          </div>

          <div className="sidebar-footer">
            <span>{projects.length} projects</span>
            <span>{tasks.length} tasks</span>
          </div>
        </>
      )}
    </aside>
  );
}
