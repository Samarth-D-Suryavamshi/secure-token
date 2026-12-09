import { FormEvent, useState } from "react";
import { api } from "../api";
import { repositorySourcePayload } from "../repositorySource";

type Props = {
  userId: string;
  onRefresh: () => Promise<void>;
  onNotify: (msg: string, isError?: boolean) => void;
};

/** Register a project and connect its repository. The creator becomes the project OWNER (server-side). */
export function ConnectRepositoryForm({ userId, onRefresh, onNotify }: Props) {
  const [registering, setRegistering] = useState(false);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    setRegistering(true);
    try {
      const repositorySource = String(form.get("repository") || "").trim();
      await api("/api/projects", {
        method: "POST",
        body: JSON.stringify({
          owner_user_id: userId,
          name: form.get("name"),
          ...repositorySourcePayload(repositorySource),
          is_authorized: form.get("authorized") === "on",
        }),
      });
      onNotify("Workspace project registered");
      formElement.reset();
      await onRefresh();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Project registration failed", true);
    } finally {
      setRegistering(false);
    }
  };

  return (
    <div className="drawer-section">
      <h3>Register &amp; authorize workspace</h3>
      <form className="inline-form" onSubmit={submit}>
        <input className="field" name="name" placeholder="Project name" aria-label="Project name" required />
        <input className="field" name="repository" placeholder="Local repository path or public HTTPS Git URL"
               aria-label="Repository" autoComplete="off" required />
        <p className="muted-text">Public GitHub, GitLab, and Bitbucket links are checked out for analysis. Private repositories must be available as a local checkout.</p>
        <label className="checkbox-row">
          <input name="authorized" type="checkbox" defaultChecked />
          <span>Authorize workspace access</span>
        </label>
        <button type="submit" className="btn-primary" disabled={registering}>
          {registering ? "Connecting..." : "Connect repository"}
        </button>
      </form>
    </div>
  );
}
