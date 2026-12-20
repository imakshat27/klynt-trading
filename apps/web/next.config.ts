import type { NextConfig } from "next";

// In production Caddy routes /api/* to the backend before requests reach Next.js. In local
// development there is no Caddy, so Next.js forwards /api/* to the API itself. Either way the
// browser only ever talks to one origin, which keeps the session cookie simple and same-site.
const apiOrigin = process.env.KLYNT_API_ORIGIN ?? (process.env.NODE_ENV === "development" ? "http://127.0.0.1:8000" : "");

const config: NextConfig = {
  transpilePackages: ["@klynt/ui"],
  poweredByHeader: false,
  // Don't write AGENTS.md or upgrade notes into the repo during dev and build.
  agentRules: false,
  experimental: { agentUpgrade: false },
  async rewrites() {
    return apiOrigin ? [{ source: "/api/:path*", destination: `${apiOrigin}/api/:path*` }] : [];
  },
};

export default config;
