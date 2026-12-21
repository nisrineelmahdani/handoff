import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  async rewrites() {
    return ["/api/github", "/api/github/auth", "/pipeline", "/pipeline/:path*"].map(source => ({
      source, destination: "http://127.0.0.1:8100" + source,
    }));
  },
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
