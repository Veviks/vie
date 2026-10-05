import { Navigate, Outlet, useLocation } from "react-router";

import { useAuth } from "../auth";
import { onboardingDeferred } from "../screens/Welcome";

export function RequireAuth() {
  const { state } = useAuth();
  const location = useLocation();

  if (state.status === "loading") return <div className="splash" aria-busy="true" />;
  if (state.status === "signedOut") return <Navigate to="/login" replace />;
  if (state.me.needs_onboarding && !onboardingDeferred() && location.pathname !== "/welcome") {
    return <Navigate to="/welcome" replace />;
  }
  return <Outlet />;
}
