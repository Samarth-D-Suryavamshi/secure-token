import { ActiveDrawer, RoutingDecision } from "../types";
import { Session } from "./AuthGate";
import { CloseIcon, SettingsIcon } from "./Icons";
import { MfaEnrollment } from "./MfaEnrollment";

type TopBarDrawersProps = {
  drawer: ActiveDrawer;
  onClose: () => void;
  session: Session;
  routingPolicy: "fixed" | "cost_transfer";
  executionClass: "CENTRAL" | "LOCAL";
  onChangeRoutingConfig: (policy: "fixed" | "cost_transfer", executionClass: "CENTRAL" | "LOCAL") => void;
  onDecideRoute: (policy: "fixed" | "cost_transfer", executionClass: "CENTRAL" | "LOCAL") => Promise<RoutingDecision | null>;
  onSignOut: () => Promise<void>;
  onRefresh: () => Promise<void>;
  onNotify: (msg: string, isError?: boolean) => void;
};

export function TopBarDrawers({
  drawer,
  onClose,
  session,
  routingPolicy,
  executionClass,
  onChangeRoutingConfig,
  onDecideRoute,
  onSignOut,
  onRefresh,
  onNotify,
}: TopBarDrawersProps) {
  if (drawer === "none") return null;

  return (
    <div className="drawer-backdrop" onClick={onClose} role="dialog" aria-modal="true">
      <div className="drawer-panel" onClick={(event) => event.stopPropagation()}>
        <div className="drawer-header">
          <h2>
            <SettingsIcon />
            <span>Settings</span>
          </h2>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close panel">
            <CloseIcon />
          </button>
        </div>

        <div className="drawer-body">
          <>
              <div className="drawer-section">
                <div className="card-header">
                  <h3>Account</h3>
                  {session.account.totp_enabled ? <span className="badge ok">MFA on</span> : <span className="badge warn">MFA off</span>}
                </div>
                <p className="muted-text">{session.account.display_name} · {session.account.email}</p>
                {!session.account.totp_enabled && (
                  <>
                    <p className="muted-text">Owners and admins need two-factor authentication to change roles, agents and grants.</p>
                    <MfaEnrollment onEnabled={onRefresh} onNotify={onNotify} />
                  </>
                )}
                <div className="btn-row">
                  <button type="button" className="btn-secondary" onClick={() => void onSignOut()}>Sign out</button>
                </div>
              </div>

              <div className="drawer-section">
                <h3>Routing policy</h3>
                <p className="muted-text">
                  Experimental routing parameters remain configurable and are not scientifically validated.
                </p>
                <div className="field-row">
                  <select
                    className="field"
                    aria-label="Routing policy"
                    value={routingPolicy}
                    onChange={(event) => onChangeRoutingConfig(event.target.value as "fixed" | "cost_transfer", executionClass)}
                  >
                    <option value="fixed">fixed</option>
                    <option value="cost_transfer">cost_transfer</option>
                  </select>
                  <select
                    className="field"
                    aria-label="Execution class"
                    value={executionClass}
                    onChange={(event) => onChangeRoutingConfig(routingPolicy, event.target.value as "CENTRAL" | "LOCAL")}
                  >
                    <option value="CENTRAL">CENTRAL</option>
                    <option value="LOCAL">LOCAL</option>
                  </select>
                </div>
                <button type="button" className="btn-secondary" onClick={() => void onDecideRoute(routingPolicy, executionClass)}>
                  Test route decision
                </button>
              </div>

              <div className="drawer-section">
                <h3>Environment configuration</h3>
                <p className="muted-text">
                  Configure provider credentials only through host environment variables.
                </p>
                <pre className="code-block">
                  DATABASE_URL{"\n"}
                  SANDBOX_TIMEOUT_SECONDS{"\n"}
                  CORRECTION_BUDGET_TOTAL{"\n"}
                  OPENAI_API_KEY / ANTHROPIC_API_KEY / GEMINI_API_KEY
                </pre>
              </div>
          </>
        </div>
      </div>
    </div>
  );
}
