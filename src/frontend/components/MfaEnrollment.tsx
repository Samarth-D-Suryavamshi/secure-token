import { FormEvent, useState } from "react";
import { api } from "../api";

type Enrollment = { secret: string; provisioning_uri: string };

/** Enroll an authenticator app (spec 02). Required before any privileged action (roles, agents, grants). The secret
 *  is shown once for entry into the app and is never stored by the browser. */
export function MfaEnrollment({ onEnabled, onNotify }: { onEnabled: () => Promise<void>; onNotify: (m: string, e?: boolean) => void }) {
  const [enrollment, setEnrollment] = useState<Enrollment | null>(null);
  const [busy, setBusy] = useState(false);

  const start = async () => {
    setBusy(true);
    try {
      setEnrollment(await api<Enrollment>("/api/v1/auth/totp/enroll", { method: "POST" }));
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Could not start MFA enrollment", true);
    } finally {
      setBusy(false);
    }
  };

  const confirm = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const code = String(new FormData(event.currentTarget).get("code") || "").trim();
    setBusy(true);
    try {
      await api("/api/v1/auth/totp/confirm", { method: "POST", body: JSON.stringify({ code }) });
      setEnrollment(null);
      onNotify("Two-factor authentication enabled");
      await onEnabled();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Code not accepted", true);
    } finally {
      setBusy(false);
    }
  };

  if (!enrollment) {
    return (
      <div className="btn-row">
        <button type="button" className="btn-primary" disabled={busy} onClick={() => void start()}>
          Enable two-factor authentication
        </button>
      </div>
    );
  }
  return (
    <form className="inline-form" onSubmit={confirm} aria-label="Confirm two-factor authentication">
      <p className="muted-text">Add this key to your authenticator app, then enter the 6-digit code it shows.</p>
      <pre className="code-block" aria-label="Authenticator setup key">{enrollment.secret}</pre>
      <p className="muted-text"><a href={enrollment.provisioning_uri}>Open in authenticator app</a></p>
      <input className="field" name="code" inputMode="numeric" placeholder="6-digit code" aria-label="6-digit code"
             autoComplete="one-time-code" required />
      <button type="submit" className="btn-primary" disabled={busy}>Confirm</button>
    </form>
  );
}
