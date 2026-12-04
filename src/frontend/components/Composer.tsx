import { FormEvent, KeyboardEvent } from "react";
import { Project, Task } from "../types";
import { PlusIcon, SendIcon, TerminalIcon } from "./Icons";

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
};

export function Composer({
  promptText,
  onChangePrompt,
  onSubmitPrompt,
  activeProject,
  activeTask,
  routingPolicy,
  showToolRunner,
  onToggleToolRunner,
  onToggleRoutingPolicy,
  onOpenSettings,
  submitting,
}: ComposerProps) {
  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    void onSubmitPrompt();
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void onSubmitPrompt();
    }
  };

  const canSend = promptText.trim().length > 0 && !submitting;

  return (
    <div className="composer-dock">
      <form className="composer-pill" onSubmit={handleSubmit}>
        <textarea
          className="composer-input"
          rows={1}
          value={promptText}
          onChange={(event) => onChangePrompt(event.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={
            activeTask
              ? "Describe a follow-up requirement draft or new task for Secure Token..."
              : "Ask Secure Token to create a verified development task..."
          }
          aria-label="Copilot prompt input"
        />
        <div className="composer-footer">
          <div className="composer-chips">
            <button
              type="button"
              className="chip-btn"
              onClick={onOpenSettings}
              title="Configure or switch workspace project"
            >
              <PlusIcon size={13} />
              <span>{activeProject ? activeProject.name : "Add workspace"}</span>
            </button>

            {activeTask && (
              <button
                type="button"
                className={`chip-btn${showToolRunner ? " active" : ""}`}
                onClick={onToggleToolRunner}
              >
                <TerminalIcon size={13} />
                <span>Tools</span>
              </button>
            )}

            <button
              type="button"
              className="chip-btn"
              onClick={onToggleRoutingPolicy}
              title="Toggle experimental routing policy"
            >
              <span>Policy: {routingPolicy}</span>
            </button>
          </div>

          <button
            type="submit"
            className={`send-btn${canSend ? " ready" : ""}`}
            disabled={!canSend}
            aria-label="Send prompt"
            title="Send"
          >
            <SendIcon />
          </button>
        </div>
      </form>
      <p className="composer-disclaimer">
        Secure Token enforces R2 requirement approval, sandbox boundaries, and authoritative evaluation gates.
      </p>
    </div>
  );
}
