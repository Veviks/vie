import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";

import { api, ApiError, getToken, setToken, type Me } from "./api";
import { finishIntro } from "./intro";

type AuthState =
  | { status: "loading" }
  | { status: "offline" } // signed in, but Vie can't be reached right now
  | { status: "signedOut"; error?: string }
  | { status: "signedIn"; me: Me };

type AuthContextValue = {
  state: AuthState;
  retry: () => Promise<void>;
  /** Reload the signed-in user without showing the splash. */
  refresh: () => Promise<void>;
  acceptToken: (token: string) => Promise<void>;
  signOut: () => Promise<void>;
};

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>(() =>
    getToken() ? { status: "loading" } : { status: "signedOut" },
  );

  const loadMe = useCallback(async () => {
    try {
      setState({ status: "signedIn", me: await api<Me>("/api/me") });
    } catch (error) {
      // A network problem doesn't sign you out; only a rejected session does.
      if (!(error instanceof ApiError) || error.status >= 500) setState({ status: "offline" });
      else setState({ status: "signedOut", error: error.status === 401 ? undefined : error.message });
    }
  }, []);

  useEffect(() => {
    if (getToken()) void loadMe();
  }, [loadMe]);

  // The intro fades once we know whether to show the app, the login screen or "offline".
  useEffect(() => {
    if (state.status !== "loading") finishIntro();
  }, [state.status]);

  const acceptToken = useCallback(
    async (token: string) => {
      setToken(token);
      setState({ status: "loading" });
      await loadMe();
    },
    [loadMe],
  );

  const signOut = useCallback(async () => {
    await api("/api/auth/logout", { method: "POST" }).catch(() => undefined);
    setToken(null);
    setState({ status: "signedOut" });
  }, []);

  const retry = useCallback(async () => {
    setState({ status: "loading" });
    await loadMe();
  }, [loadMe]);

  return <AuthContext.Provider value={{ state, acceptToken, signOut, retry, refresh: loadMe }}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used inside AuthProvider");
  return value;
}

export function useMe(): Me {
  const { state } = useAuth();
  if (state.status !== "signedIn") throw new Error("useMe needs a signed-in user");
  return state.me;
}
