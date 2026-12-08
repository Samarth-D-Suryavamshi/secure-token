import { FormEvent, useCallback, useEffect, useState } from "react";
import { api } from "../api";

type Member = {
  display_name: string;
  role: string;
  membership_id?: string;
  user_id?: string;
  email?: string;
  row_version?: number;
};
type Invitation = { invitation_id: string; email: string; role: string; status: string; expires_at: string };

type TeamPanelProps = {
  projectId: string;
  role: "OWNER" | "ADMIN" | "MEMBER" | "VIEWER";
  currentUserId: string;
  onNotify: (msg: string, isError?: boolean) => void;
};

const ASSIGNABLE = ["ADMIN", "MEMBER", "VIEWER"];

/** Project members and invitations (spec 02). The server enforces every rule shown here. */
export function TeamPanel({ projectId, role, currentUserId, onNotify }: TeamPanelProps) {
  const [members, setMembers] = useState<Member[]>([]);
  const [invitations, setInvitations] = useState<Invitation[]>([]);
  const [issuedToken, setIssuedToken] = useState<string | null>(null);
  const manages = role === "OWNER" || role === "ADMIN";

  const load = useCallback(async () => {
    if (role === "VIEWER") return;
    try {
      setMembers(await api<Member[]>(`/api/v1/projects/${projectId}/members`));
      setInvitations(manages ? await api<Invitation[]>(`/api/v1/projects/${projectId}/invitations`) : []);
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Unable to load team", true);
    }
  }, [projectId, role, manages, onNotify]);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  const invite = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    try {
      const created = await api<{ token: string }>(`/api/v1/projects/${projectId}/invitations`, {
        method: "POST",
        body: JSON.stringify({ email: form.get("email"), role: form.get("role") }),
      });
      setIssuedToken(created.token);
      formElement.reset();
      await load();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Invitation failed", true);
    }
  };

  const changeRole = async (member: Member, next: string) => {
    try {
      await api(`/api/v1/projects/${projectId}/members/${member.membership_id}`, {
        method: "PATCH",
        body: JSON.stringify({ role: next, row_version: member.row_version }),
      });
      onNotify(`${member.display_name} is now ${next}`);
      await load();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Role change failed", true);
    }
  };

  const remove = async (member: Member) => {
    try {
      await api(`/api/v1/projects/${projectId}/members/${member.membership_id}`, { method: "DELETE" });
      onNotify(`${member.display_name} removed`);
      await load();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Removal failed", true);
    }
  };

  const revoke = async (invitationId: string) => {
    try {
      await api(`/api/v1/projects/${projectId}/invitations/${invitationId}/revoke`, { method: "POST" });
      await load();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Revoke failed", true);
    }
  };

  if (role === "VIEWER") {
    return (
      <div className="drawer-section">
        <h3>Team</h3>
        <p className="muted-text">Viewers cannot see the member list.</p>
      </div>
    );
  }

  return (
    <div className="drawer-section">
      <div className="card-header">
        <h3>Team</h3>
        <span className="badge accent">{role}</span>
      </div>
      <div className="sub-list" aria-label="Project members">
        {members.map((member) => (
          <div key={member.membership_id ?? member.display_name} className="sub-item">
            <div className="card-header">
              <span>{member.display_name}{member.email ? ` · ${member.email}` : ""}</span>
              <span className="badge">{member.role}</span>
            </div>
            {manages && member.membership_id && member.role !== "OWNER" && member.user_id !== currentUserId && (
              <div className="btn-row">
                <select className="field" aria-label={`Role for ${member.display_name}`} value={member.role}
                        onChange={(event) => void changeRole(member, event.target.value)}>
                  {ASSIGNABLE.map((r) => <option key={r} value={r}>{r}</option>)}
                </select>
                <button type="button" className="btn-danger" onClick={() => void remove(member)}>Remove</button>
              </div>
            )}
          </div>
        ))}
      </div>
      {manages && (
        <>
          <form className="inline-form" onSubmit={invite}>
            <div className="field-row">
              <input className="field" name="email" type="email" placeholder="Invitee email" required />
              <select className="field" name="role" aria-label="Invitation role" defaultValue="MEMBER">
                {ASSIGNABLE.filter((r) => role === "OWNER" || r !== "ADMIN").map((r) => <option key={r} value={r}>{r}</option>)}
              </select>
            </div>
            <button type="submit" className="btn-primary">Invite</button>
          </form>
          {issuedToken && (
            <>
              <p className="muted-text">Invitation token — shown once; share it with the invitee securely (expires in 48 hours).</p>
              <pre className="code-block">{issuedToken}</pre>
            </>
          )}
          {invitations.filter((i) => i.status === "PENDING").map((invitation) => (
            <div key={invitation.invitation_id} className="sub-item">
              <div className="card-header">
                <span>{invitation.email} · {invitation.role}</span>
                <button type="button" className="btn-secondary" onClick={() => void revoke(invitation.invitation_id)}>Revoke</button>
              </div>
              <p className="muted-text">expires {new Date(invitation.expires_at).toLocaleString()}</p>
            </div>
          ))}
        </>
      )}
    </div>
  );
}
