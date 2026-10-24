import { useEffect } from "react";
import { Navigate, Outlet, useLocation } from "react-router";

import { alertsApi } from "../alerts";
import { applyPalette } from "../theme";

import { useAuth } from "../auth";
import { Brand } from "./Brand";
import { Breath } from "./Breath";
import { onboardingDeferred } from "../screens/Welcome";

export function RequireAuth() {
  const { state, retry } = useAuth();
  const location = useLocation();
  const signedIn = state.status === "signedIn";

  // The theme lives on the account: pick it up on every device after sign-in.
  useEffect(() => {
    if (signedIn)
      alertsApi
        .settings()
        .then((s) => applyPalette(s.palette))
        .catch(() => undefined);
  }, [signedIn]);

  if (state.status === "loading") {
    return (
      <div className="splash">
        <Breath size={64} />
      </div>
    );
  }
  if (state.status === "offline") {
    return (
      <main className="screen screen--auth">
        <Brand />
        <div className="auth-actions">
          <p className="notice" role="alert">
            Can't reach Vie right now. Check your connection.
          </p>
          <button className="button button--primary" onClick={() => void retry()}>
            Try again
          </button>
        </div>
      </main>
    );
  }
  if (state.status === "signedOut") return <Navigate to="/login" replace />;
  if (state.me.needs_onboarding && !onboardingDeferred() && !["/welcome", "/onboarding"].includes(location.pathname)) {
    return <Navigate to="/welcome" replace />;
  }
  return <Outlet />;
}
