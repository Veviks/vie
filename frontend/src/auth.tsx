import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";

import { api, ApiError, getToken, setToken, type Me } from "./api";

type AuthState =
  | { status: "loading" }
  | { status: "signedOut"; error?: string }
  | { status: "signedIn"; me: Me };

type AuthContextValue = {
  state: AuthState;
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
      if (!(error instanceof ApiError)) setState({ status: "signedOut", error: "Can't reach Vie right now." });
      else setState({ status: "signedOut", error: error.status === 401 ? undefined : error.message });
    }
  }, []);

  useEffect(() => {
    if (getToken()) void loadMe();
  }, [loadMe]);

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

  return <AuthContext.Provider value={{ state, acceptToken, signOut }}>{children}</AuthContext.Provider>;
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
