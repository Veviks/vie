import { useEffect, useRef, useState } from "react";
import { Navigate, useNavigate } from "react-router";

import { useAuth } from "../auth";
import { Breath } from "../components/Breath";

/** Google sends the browser here with the session token in the URL fragment. */
export function AuthCallback() {
  const { acceptToken } = useAuth();
  const navigate = useNavigate();
  const [token] = useState(() => new URLSearchParams(window.location.hash.slice(1)).get("token"));
  const handled = useRef(false);

  useEffect(() => {
    if (!token || handled.current) return;
    handled.current = true;
    // Take the token out of the address bar and history right away.
    window.history.replaceState(null, "", "/auth");
    void acceptToken(token).then(() => navigate("/", { replace: true }));
  }, [token, acceptToken, navigate]);

  if (!token) return <Navigate to="/login" replace />;
  return (
    <div className="splash">
      <Breath size={64} label="Signing you in" />
    </div>
  );
}
