import type { Metadata, Viewport } from "next";
import { Hanken_Grotesk } from "next/font/google";
import type { ReactNode } from "react";

import { Providers } from "@/components/providers";
import { PREFS_BOOTSTRAP } from "@/lib/prefs-script";

import "./globals.css";

// Hanken Grotesk: a calm grotesk with true tabular figures, so prices line up in columns.
const ui = Hanken_Grotesk({ subsets: ["latin"], variable: "--font-ui", display: "swap" });

export const metadata: Metadata = {
  title: { default: "Klynt", template: "%s · Klynt" },
  description: "Your self-hosted trading workspace",
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: dark)", color: "#0b0d11" },
    { media: "(prefers-color-scheme: light)", color: "#e6e8ec" },
  ],
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    // Theme and density are set before first paint by the inline script, so the server
    // markup can't know them; suppress the expected attribute mismatch on <html> only.
    <html lang="en-IN" data-theme="light" data-density="comfortable" className={ui.variable} suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: PREFS_BOOTSTRAP }} />
      </head>
      <body className="min-h-screen text-text antialiased">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
