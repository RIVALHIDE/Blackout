import type { NextConfig } from "next";

const config: NextConfig = {
  experimental: {
    // Leave headroom for FastAPI to return its own 50 MiB upload error.
    proxyClientMaxBodySize: 52 * 1024 * 1024,
    // Automatic linkage evaluates several protection policies across large uploaded tables.
    proxyTimeout: 300_000,
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${process.env.BLACKOUT_API_ORIGIN ?? "http://127.0.0.1:8000"}/api/:path*` }];
  },
};

export default config;
