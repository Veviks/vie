import { Link, Navigate, useLocation } from "react-router";

import { loginUrl } from "../api";
import { useAuth } from "../auth";
import { Brand } from "../components/Brand";

const errors: Record<string, string> = {
  cancelled: "Sign-in didn't finish. Try again when you're ready.",
  unverified: "That Google account's email isn't verified yet.",
};

export function Login() {
  const { state } = useAuth();
  const { hash } = useLocation();
  if (state.status === "signedIn" || state.status === "offline") return <Navigate to="/" replace />;

  const code = new URLSearchParams(hash.slice(1)).get("error");
  const error = (code && errors[code]) || (state.status === "signedOut" ? state.error : undefined);

  return (
    <main className="screen screen--auth">
      <Brand />
      <div className="auth-actions">
        {error && <p className="notice" role="alert">{error}</p>}
        <a className="button button--primary" href={loginUrl}>
          Continue with Google
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M5 12h14M13 6l6 6-6 6" />
          </svg>
        </a>
        <Link className="button button--secondary button--wide" to="/demo">
          Try the demo
        </Link>
        <p className="fine-print">
          Vie is invite-only.
          <br />
          No invite yet? Ask Eva to add you.
        </p>
      </div>
    </main>
  );
}
