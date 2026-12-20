"use client";

import { useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

import { Api, ApiError } from "./api";
import { usePoll } from "./hooks";
import type { Me, SystemHealth } from "./types";

type Session = {
  me: Me;
  health: SystemHealth | undefined;
  /** "paper" until a live broker is connected. */
  mode: "paper" | "live";
  emergencyStop: boolean;
  refreshHealth: () => Promise<void>;
};

const SessionContext = createContext<Session | null>(null);

/** Loads the signed-in user, or sends the visitor to the login page. */
export function SessionProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const [me, setMe] = useState<Me | null>(null);
  const health = usePoll(Api.health, 3000);

  useEffect(() => {
    Api.me()
      .then(setMe)
      .catch((e) => {
        if (e instanceof ApiError && e.status === 401) router.replace("/");
      });
  }, [router]);

  useEffect(() => {
    if (health.error instanceof ApiError && health.error.status === 401) router.replace("/");
  }, [health.error, router]);

  if (!me) {
    return (
      <div className="grid min-h-screen place-items-center">
        <span className="size-6 animate-spin rounded-full border-2 border-accent border-r-transparent" aria-label="Loading" />
      </div>
    );
  }

  const mode = health.data?.broker.mode === "live" ? "live" : "paper";
  return (
    <SessionContext.Provider
      value={{
        me,
        health: health.data,
        mode,
        emergencyStop: health.data?.risk_engine.emergency_stop ?? false,
        refreshHealth: health.refresh,
      }}
    >
      {children}
    </SessionContext.Provider>
  );
}

export function useSession(): Session {
  const ctx = useContext(SessionContext);
  if (!ctx) throw new Error("useSession must be used inside SessionProvider");
  return ctx;
}
