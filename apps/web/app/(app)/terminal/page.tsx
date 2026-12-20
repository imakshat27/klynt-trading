import type { Metadata } from "next";
import { Suspense } from "react";

import { Terminal } from "@/components/terminal/terminal";

export const metadata: Metadata = { title: "Terminal" };

export default function TerminalPage() {
  // The selected stock lives in the URL (?s=INFY), so links and reloads keep it. Reading the
  // URL on the client needs a Suspense boundary in Next.js.
  return (
    <Suspense>
      <Terminal />
    </Suspense>
  );
}
