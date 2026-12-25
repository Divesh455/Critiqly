import { useEffect, useState } from "react";
import { SpinnerIcon } from "../components/Icons";
import { Dashboard } from "../features/Dashboard";
import { Login } from "../features/Login";
import { api } from "../services/api";
import type { UserProfile } from "../types/api";

export function App() {
  const [user, setUser] = useState<UserProfile | null | undefined>(undefined);

  function loadSession() {
    api<UserProfile>("/auth/me").then(setUser, () => setUser(null));
  }

  useEffect(() => {
    loadSession();
  }, []);

  function signOut() {
    void api("/auth/logout", undefined, "POST")
      .catch(() => undefined)
      .finally(() => setUser(null));
  }

  if (user === undefined) {
    return (
      <div className="ocean-bg flex min-h-screen items-center justify-center gap-2 text-sm text-slate-400" role="status">
        <SpinnerIcon className="h-4 w-4 text-sky-400" /> Loading Critiqly…
      </div>
    );
  }
  if (!user) return <Login onDone={loadSession} />;
  return <Dashboard user={user} onSignOut={signOut} />;
}
