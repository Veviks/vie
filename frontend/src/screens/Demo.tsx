import { useCallback, useEffect, useRef, useState } from "react";
import { Link, Navigate, useNavigate } from "react-router";

import { ApiError, getToken, startDemo } from "../api";
import { useAuth } from "../auth";
import { Brand } from "../components/Brand";
import { Breath } from "../components/Breath";

/** /demo: the link to share. Opens a new demo, unless this device is already signed in. */
export function Demo() {
  const { state, acceptToken } = useAuth();
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);
  const started = useRef(false);

  const open = useCallback(async () => {
    setError(null);
    try {
      await acceptToken(await startDemo());
      navigate("/", { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Can't reach Vie right now. Check your connection.");
    }
  }, [acceptToken, navigate]);

  useEffect(() => {
    // Never replace a session that's already on this device.
    if (state.status !== "signedOut" || started.current || getToken()) return;
    started.current = true;
    void open();
  }, [state.status, open]);

  if (state.status === "signedIn" && state.me.is_demo) return <Navigate to="/" replace />;

  if (error || (!started.current && (state.status === "signedIn" || state.status === "offline"))) {
    return (
      <main className="screen screen--auth">
        <Brand />
        <div className="auth-actions">
          <p className="notice" role="alert">
            {error ?? "You're already signed in to Vie here. To see the demo, sign out first or open this link in a private window."}
          </p>
          {error ? (
            <button type="button" className="button button--primary" onClick={() => void open()}>
              Try again
            </button>
          ) : (
            <Link className="button button--primary" to="/" replace>
              Open your Vie
            </Link>
          )}
          {error && (
            <Link className="button button--quiet" to="/login" replace>
              Back
            </Link>
          )}
        </div>
      </main>
    );
  }
  return (
    <div className="splash">
      <Breath size={64} label="Opening the demo" />
    </div>
  );
}
