import type { Metadata, Viewport } from "next";
import { Figtree } from "next/font/google";
import type { ReactNode } from "react";

import { Providers } from "@/components/providers";
import { PREFS_BOOTSTRAP } from "@/lib/prefs-script";

import "./globals.css";

const figtree = Figtree({ subsets: ["latin"], variable: "--font-figtree", display: "swap" });

export const metadata: Metadata = {
  title: { default: "Klynt", template: "%s · Klynt" },
  description: "Your self-hosted trading workspace",
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: dark)", color: "#141a2a" },
    { media: "(prefers-color-scheme: light)", color: "#f6f7fb" },
  ],
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    // Theme and density are set before first paint by the inline script, so the server
    // markup can't know them; suppress the expected attribute mismatch on <html> only.
    <html lang="en-IN" data-theme="dark" data-density="comfortable" className={figtree.variable} suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: PREFS_BOOTSTRAP }} />
      </head>
      <body className="min-h-screen bg-bg text-text antialiased">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
