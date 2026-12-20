"use client";

import type { ReactNode } from "react";

import { QuotesProvider } from "@/lib/quotes";
import { SessionProvider } from "@/lib/session";

import { TopBar } from "./top-bar";

export function AppShell({ children }: { children: ReactNode }) {
  return (
    <SessionProvider>
      <QuotesProvider>
        <div className="flex min-h-screen flex-col">
          <TopBar />
          <main className="mx-auto w-full max-w-[1800px] flex-1 px-4 py-[var(--gap)] lg:px-6">{children}</main>
        </div>
      </QuotesProvider>
    </SessionProvider>
  );
}

/** Page heading row: a title on the left, page-level controls on the right. */
export function PageHeader({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="mb-[var(--gap)] flex flex-wrap items-center justify-between gap-3">
      <h1 className="text-2xl font-bold tracking-tight">{title}</h1>
      {children ? <div className="flex flex-wrap items-center gap-2">{children}</div> : null}
    </div>
  );
}
