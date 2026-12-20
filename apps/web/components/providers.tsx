"use client";

import type { ReactNode } from "react";

import { PrefsProvider } from "@/lib/prefs";

import { ToastProvider } from "./ui";

/** App-wide client state that every page (signed in or not) shares. */
export function Providers({ children }: { children: ReactNode }) {
  return (
    <PrefsProvider>
      <ToastProvider>{children}</ToastProvider>
    </PrefsProvider>
  );
}
