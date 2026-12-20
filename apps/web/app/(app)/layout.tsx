import type { ReactNode } from "react";

import { AppShell } from "@/components/app-shell";

/** Every signed-in screen shares this frame: session check, top bar, live quotes. */
export default function SignedInLayout({ children }: { children: ReactNode }) {
  return <AppShell>{children}</AppShell>;
}
