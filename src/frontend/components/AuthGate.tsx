import { FormEvent, useState } from "react";
import { api, ApiError } from "../api";
import { SparkleIcon } from "./Icons";

export type Account = {
  user_id: string;
  email: string;
  display_name: string;
  account_status: string;
  totp_enabled: boolean;
};

export type ProjectEntry = {
  project_id: string;
  name: string;
  role: "OWNER" | "ADMIN" | "MEMBER" | "VIEWER";
  dashboard_route: string;
};

export type Session = { account: Account; projects: ProjectEntry[] };

type AuthGateProps = {
  title?: string;
  onAuthenticated: (session: Session) => void;
};

/** Sign-in and invitation-based registration (spec 02: there is no open self-registration). */
export function AuthGate({ title = "Secure Token", onAuthenticated }: AuthGateProps) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [needsTotp, setNeedsTotp] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const signIn = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError(null);
    try {
      await api("/api/v1/auth/login", {
        method: "POST",
        body: JSON.stringify({
          email: form.get("email"),
          password: form.get("password"),
          totp: form.get("totp") || null,
        }),
      });
      const invitation = String(form.get("invitation") || "").trim();
      if (invitation) {
        await api("/api/v1/auth/invitations/accept", { method: "POST", body: JSON.stringify({ token: invitation }) });
      }
      onAuthenticated(await api<Session>("/api/v1/me"));
    } catch (err) {
      if (err instanceof ApiError && err.code === "MFA_REQUIRED") {
        setNeedsTotp(true);
        setError("Enter the 6-digit code from your authenticator app.");
      } else {
        setError(err instanceof Error ? err.message : "Sign-in failed");
      }
    } finally {
      setBusy(false);
    }
  };

  const register = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError(null);
    try {
      await api("/api/v1/auth/register", {
        method: "POST",
        body: JSON.stringify({
          invitation_token: form.get("invitation"),
          email: form.get("email"),
          display_name: form.get("name"),
          password: form.get("password"),
        }),
      });
      setNotice("Account created. Sign in with the same invitation token to join the project.");
      setMode("login");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Registration failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="gemini-shell">
      <div className="gemini-main">
        <main className="copilot-scroll">
          <div className="copilot-container">
            <section className="welcome-hero" aria-label="Sign in">
              <h1 className="welcome-title">{title}</h1>
              <p className="welcome-subtitle">
                {mode === "login" ? "Sign in to your workspace" : "Join a project with your invitation"}
              </p>
              <div className="assistant-row">
                <div className="assistant-avatar">
                  <SparkleIcon size={16} />
                </div>
                <div className="assistant-card">
                  {notice && <div className="status-banner info" role="status"><span>{notice}</span></div>}
                  {error && <div className="status-banner error" role="alert"><span>{error}</span></div>}
                  {mode === "login" ? (
                    <form className="inline-form" onSubmit={signIn}>
                      <input className="field" name="email" type="email" placeholder="Email" autoComplete="username" required />
                      <input className="field" name="password" type="password" placeholder="Password"
                             autoComplete="current-password" required />
                      {needsTotp && (
                        <input className="field" name="totp" inputMode="numeric" placeholder="Authenticator code"
                               autoComplete="one-time-code" />
                      )}
                      <input className="field" name="invitation" placeholder="Invitation token (optional)"
                             autoComplete="off" />
                      <div className="btn-row">
                        <button type="submit" className="btn-primary" disabled={busy}>
                          {busy ? "Signing in..." : "Sign in"}
                        </button>
                        <button type="button" className="btn-secondary" onClick={() => { setMode("register"); setError(null); }}>
                          I have an invitation
                        </button>
                      </div>
                    </form>
                  ) : (
                    <form className="inline-form" onSubmit={register}>
                      <input className="field" name="invitation" placeholder="Invitation token" autoComplete="off" required />
                      <input className="field" name="email" type="email" placeholder="Invited email" autoComplete="username" required />
                      <input className="field" name="name" placeholder="Display name" required />
                      <input className="field" name="password" type="password" placeholder="Password (12+ characters)"
                             autoComplete="new-password" minLength={12} required />
                      <div className="btn-row">
                        <button type="submit" className="btn-primary" disabled={busy}>
                          {busy ? "Creating..." : "Create account"}
                        </button>
                        <button type="button" className="btn-secondary" onClick={() => { setMode("login"); setError(null); }}>
                          Back to sign in
                        </button>
                      </div>
                    </form>
                  )}
                  <p className="muted-text">
                    Accounts are invitation-only. Operators create the first account with
                    {" "}<code className="md-inline-code">python -m src.st_app.bootstrap create-user</code>.
                  </p>
                </div>
              </div>
            </section>
          </div>
        </main>
      </div>
    </div>
  );
}
