import { useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, ApiError, setUnauthenticatedHandler } from "../api/client";
import type { LoginResult, Me } from "../api/types";
import { clearDrafts, setDraftKey } from "../lib/drafts";

interface AuthState {
  user: Me | null;
  loading: boolean;
  /** Set when the session ran out while the app was open; the sign-in page explains it. */
  expired: boolean;
  isOwner: boolean;
  signIn: (username: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
  refresh: () => Promise<void>;
}

const Ctx = createContext<AuthState | null>(null);

/**
 * Who is signed in. The session lives in an httpOnly cookie the app cannot read; we only ever
 * hold the user and the draft key in memory (Phase 2, 8.5).
 */
export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const [user, setUser] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);
  const [expired, setExpired] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const me = await api.get<Me>("/me", undefined, { retries: 1 });
      await setDraftKey(me.draft_key);
      setUser(me);
      setExpired(false);
    } catch (e) {
      if (e instanceof ApiError && e.code === "unauthenticated") setUser(null);
      else if (!(e instanceof ApiError)) throw e;
      else setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  useEffect(() => {
    // A 401 anywhere: forget the user but keep drafts, so they can sign in and carry on.
    setUnauthenticatedHandler(() => {
      setUser((u) => {
        if (u) setExpired(true);
        return null;
      });
      void setDraftKey(null);
    });
    return () => setUnauthenticatedHandler(null);
  }, []);

  const signIn = useCallback(
    async (username: string, password: string) => {
      await api.post<LoginResult>("/auth/login", { username, password }, { retries: 0 });
      await refresh();
    },
    [refresh],
  );

  const signOut = useCallback(async () => {
    try {
      await api.post("/auth/logout");
    } catch {
      /* signed out on this device either way */
    }
    // Sign-out clears drafts, cache and memory on this device (Phase 2, 8.5).
    await clearDrafts();
    qc.clear();
    setUser(null);
    setExpired(false);
  }, [qc]);

  const value = useMemo<AuthState>(
    () => ({ user, loading, expired, isOwner: user?.role === "owner", signIn, signOut, refresh }),
    [user, loading, expired, signIn, signOut, refresh],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth(): AuthState {
  const v = useContext(Ctx);
  if (!v) throw new Error("useAuth outside AuthProvider");
  return v;
}

/** The signed-in user; only used inside routes that require sign-in. */
export function useUser(): Me {
  const { user } = useAuth();
  if (!user) throw new Error("useUser without a user");
  return user;
}
