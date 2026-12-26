import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  async rewrites() {
    if (process.env.VERCEL) return [];
    return ["/api/github", "/api/github/auth", "/pipeline", "/pipeline/:path*"].map(source => ({
      source, destination: "http://127.0.0.1:8100" + source,
    }));
  },
  // Revision-bound GitHub evidence requires several sequential API reads.
  experimental: { proxyTimeout: 90_000 },
  env: { NEXT_PUBLIC_BROWSER_ONLY: process.env.VERCEL ? "1" : "0" },
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
